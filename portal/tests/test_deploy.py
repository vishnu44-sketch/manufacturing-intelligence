"""Deploy checks (03-Nov): the settings that come from .env (DEBUG, hosts, https cookies), WhiteNoise for the
static files, the React page with DEBUG off, and the Docker files (one image: the website and the MCP server).
Nothing is started: settings.py is read again with test values, the Docker files are only read."""
import re
import runpy
from pathlib import Path

import pytest
from django.conf import settings
from django.test import override_settings

from nopsite import settings as site_settings
from portal import views

REPO = Path(__file__).resolve().parents[2]
SETTINGS_FILE = REPO / "nopsite" / "settings.py"
REACT_HTML = "<!doctype html><title>Manufacturing Intelligence</title><div id=root></div>"


def settings_with(monkeypatch, **env):
    """settings.py read again with these .env values (None = the key is not given: an empty value, which
    settings.py treats like a missing key - and load_dotenv never overrides a key that is already set)."""
    for key, value in env.items():
        monkeypatch.setenv(key, "" if value is None else value)
    monkeypatch.setenv("APP_DB_NAME", "")    # SQLite: no MySQL driver set up for this read
    return runpy.run_path(str(SETTINGS_FILE))


def test_whitenoise_serves_the_static_files():
    assert settings.MIDDLEWARE[:2] == ["django.middleware.security.SecurityMiddleware",
                                       "whitenoise.middleware.WhiteNoiseMiddleware"]
    assert settings.STATIC_ROOT and settings.STATIC_URL == "/static/"
    assert settings.STORAGES["staticfiles"]["BACKEND"] == "whitenoise.storage.CompressedStaticFilesStorage"


def test_vites_hashed_files_may_be_kept_by_the_browser():
    assert site_settings._vite_hashed_file("", "/static/portal/app/assets/index-DO1YksTB.js")
    assert not site_settings._vite_hashed_file("", "/static/admin/css/base.css")


def test_production_values_come_from_env(monkeypatch):
    found = settings_with(monkeypatch, DJANGO_DEBUG="False", DJANGO_SECRET_KEY="k" * 50,
                          ALLOWED_HOSTS="mi.example.com, localhost", CSRF_TRUSTED_ORIGINS="https://mi.example.com",
                          DJANGO_SECURE_COOKIES=None)
    assert found["DEBUG"] is False
    assert found["ALLOWED_HOSTS"] == ["mi.example.com", "localhost"]
    assert found["CSRF_TRUSTED_ORIGINS"] == ["https://mi.example.com"]
    assert found["SESSION_COOKIE_SECURE"] and found["CSRF_COOKIE_SECURE"]   # https only without DEBUG
    assert "SECURE_PROXY_SSL_HEADER" not in found


def test_the_laptop_defaults_stay(monkeypatch):
    """No ALLOWED_HOSTS / CSRF_TRUSTED_ORIGINS in .env: as before (localhost only); DEBUG on: plain http cookies."""
    found = settings_with(monkeypatch, DJANGO_DEBUG="True", ALLOWED_HOSTS=None, CSRF_TRUSTED_ORIGINS=None,
                          DJANGO_SECURE_COOKIES=None)
    assert found["DEBUG"] is True
    assert found["ALLOWED_HOSTS"] == ["localhost", "127.0.0.1"] and found["CSRF_TRUSTED_ORIGINS"] == []
    assert not found["SESSION_COOKIE_SECURE"] and not found["CSRF_COOKIE_SECURE"]


def test_secure_cookies_and_the_https_proxy_can_be_set(monkeypatch):
    found = settings_with(monkeypatch, DJANGO_DEBUG="False", DJANGO_SECRET_KEY="k" * 50,
                          DJANGO_SECURE_COOKIES="off", DJANGO_BEHIND_HTTPS_PROXY="on")
    assert not found["SESSION_COOKIE_SECURE"]
    assert found["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")


@pytest.mark.django_db
@override_settings(DEBUG=False)
@pytest.mark.parametrize("url", ["/", "/c/5", "/history"])
def test_the_react_page_works_with_debug_off(client, tmp_path, monkeypatch, url):
    index = tmp_path / "index.html"
    index.write_text(REACT_HTML, encoding="utf-8")
    monkeypatch.setattr(views, "REACT_INDEX", index)
    response = client.get(url)
    assert response.status_code == 200 and response.content.decode() == REACT_HTML
    assert client.get("/api/me").status_code == 401                    # the API is still the API


def test_the_image_builds_the_react_app_and_collects_the_static_files():
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    assert "AS frontend" in dockerfile and "npm run build" in dockerfile
    assert "COPY --from=frontend /src/portal/static/portal/app /app/portal/static/portal/app" in dockerfile
    assert "collectstatic --noinput" in dockerfile and "COPY pdfs /app/pdfs" in dockerfile


def test_the_start_script_builds_both_indexes_once():
    script = (REPO / "docker-entrypoint.sh").read_bytes()
    assert b"\r\n" not in script                                        # runs in Linux: LF only
    text = script.decode()
    assert "index_ready QDRANT_COLLECTION mi_docs" in text and "ingest_docs" in text
    assert "index_ready QDRANT_PDF_COLLECTION mi_pdfs" in text and "ingest_pdfs" in text
    assert "flock" in text and "migrate --noinput" in text


def test_the_loader_writes_only_the_ss_gold_database():
    """16-Nov rename: the POC's own data database ss_gold and its reader ss_ai_reader; the old company name and
    the other project's database / user (still used by that project on the laptop) are gone from these files."""
    loader = (REPO / "loader" / "load_gold.py").read_text(encoding="utf-8")
    assert 'GOLD_DB = "ss_gold"' in loader and 'READER_USER = "ss_ai_reader"' in loader
    assert '("sales_month", "VARCHAR(8)"' in loader and '("sales_period_start", "DATE"' in loader
    deploy = (REPO / "DEPLOY.md").read_text(encoding="utf-8")
    assert "AI_GOLD_DATABASE=ss_gold" in deploy and "AI_DB_USER=ss_ai_reader" in deploy
    for name in ["loader/load_gold.py", "loader/make_messy_batch.py", "DEPLOY.md", "docker-compose.yml",
                 "docker-entrypoint.sh"]:
        text = (REPO / name).read_text(encoding="utf-8")
        assert "ai_gold" not in text and "nop_ai_reader" not in text and "nop_" not in text, name
        assert not re.search(r"\bNOP", text), name


def test_compose_runs_the_website_next_to_the_mcp_server():
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    assert "mi-mcp:" in compose and "mi-web:" in compose and "qdrant:" in compose
    assert '"127.0.0.1:${MI_WEB_PORT:-8094}:8000"' in compose
    assert '"gunicorn", "nopsite.wsgi:application"' in compose
    assert "DJANGO_DEBUG: ${DOCKER_DJANGO_DEBUG:-False}" in compose


def test_compose_runs_mysql_with_a_volume_and_the_app_waits_for_it():
    """Branch docker-mysql: MySQL is a compose service; its data is kept in a named volume."""
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    assert "  mysql:\n    image: mysql:8.4" in compose
    assert "- mysql_data:/var/lib/mysql" in compose and "\nvolumes:\n  mysql_data:" in compose
    assert compose.count("MYSQL_ROOT_PASSWORD: ${DOCKER_MYSQL_ROOT_PASSWORD:?") == 2  # from .env, never in the file
    assert compose.count("MYSQL_HOST: ${DOCKER_MYSQL_HOST:-mysql}") == 2            # the website and the MCP server
    assert '"127.0.0.1:${MI_MYSQL_PORT:-3307}:3306"' in compose                     # this PC only
    assert 'profiles: ["load"]' in compose and '"loader/load_gold.py"' in compose   # the one-off data load
    assert "- ./inputdata_batches:/app/inputdata_batches:ro" in compose                # the batch, no -v needed
    assert "AI_GOLD_DATABASE: ${AI_GOLD_DATABASE:-ss_gold}" in compose and "ai_gold" not in compose
    # the schemas and users: a setup service on every start (12-Nov: a first-start-only script failed once and
    # MySQL then ran for good without them); the website, the MCP server and the loader wait for it
    assert '  mysql-setup:\n    image: mysql:8.4' in compose and "docker-entrypoint-initdb.d" not in compose
    assert compose.count("      mysql-setup:\n        condition: service_completed_successfully") == 3
    assert compose.count("      mysql:\n        condition: service_healthy") == 1


def test_the_mysql_setup_script_gives_only_the_needed_rights_and_may_run_again():
    script = (REPO / "docker" / "mysql-setup" / "databases-and-users.sh").read_bytes()
    assert b"\r\n" not in script                                                    # runs in Linux: LF only
    text = script.decode()
    assert "GRANT SELECT ON \\`$GOLD\\`.* TO '$AI_DB_USER'@'%'" in text              # the AI user: read-only
    assert "GRANT ALL PRIVILEGES ON \\`$APP_DB_NAME\\`.* TO '$APP_DB_USER'@'%'" in text  # the app user: its schema only
    assert text.count("GRANT ") == 2 and "*.*" not in text                          # nothing server-wide
    assert text.count("IF NOT EXISTS") == 4 and "DROP " not in text                 # safe on every start
    assert '-p"$MYSQL_ROOT_PASSWORD' not in text                                    # no password on a command line
    assert "s/[\\]/&&/g" in text                                                    # the sed that failed on 12-Nov
    assert 'GOLD="${AI_GOLD_DATABASE:-ss_gold}"' in text and "ai_gold" not in text  # 16-Nov: the POC's own database
    assert "*.sh text eol=lf" in (REPO / ".gitattributes").read_text(encoding="utf-8")


def test_compose_runs_the_step_reader_inside_the_network_only():
    """09-Dec: mi-cad (the Cost Estimator's STEP reader, cad/) - its own image, no host port, called by mi-web."""
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    block = compose.split("  mi-cad:", 1)[1].split("\nvolumes:", 1)[0]
    assert "build: ./cad" in block and "restart: unless-stopped" in block
    assert "ports:" not in block                                          # internal only
    assert "CAD_SERVICE_URL: http://mi-cad:8000" in compose
    dockerfile = (REPO / "cad" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in dockerfile and "requirements.txt" in dockerfile
    assert "cadquery==" in (REPO / "cad" / "requirements.txt").read_text(encoding="utf-8")
    deploy = (REPO / "DEPLOY.md").read_text(encoding="utf-8")
    assert "mi-cad" in deploy and "seed_cost_demo" in deploy and "train_cost_model" in deploy

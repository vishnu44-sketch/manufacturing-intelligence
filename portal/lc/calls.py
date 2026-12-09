"""LangChain step D: one AI call of the app through a LangChain chain, with the app's safety rules.

agent.py builds an LcRequest (which chain + the values of its prompt template) for every AI call and
agent._ask_ai() hands it to chat() here. Around the call agent._ask_ai() keeps: the main model first,
the backup model after a daily limit, the token count and the time per step.

The rules for the errors LangChain's ChatOpenAI raises (openai.*) (18-Nov: the model chain, agent._ask_models,
moves on to the next model after each of these errors - 19-Nov: on either Groq key):
- per-minute limit (429)        -> the main Groq model (on either key) waits as Groq asks and tries again (at most
                                   RATE_LIMIT_RETRIES times), then ModelBusy; the backup model: ModelBusy at once;
                                   19-Nov: switch=True (the other Groq key can take this call now, agent._ask_models)
                                   -> MinuteLimit at once, with the seconds until this key's limit resets (minute_reset)
- daily limit (429 "tokens per day (TPD)") -> DailyLimitReached
- request too large (413, or a context-length error) -> RequestTooLarge (a smaller request may still go)
- network error                 -> try once more after 3 s, then ModelDown ("could not be reached")
- a timeout / server error (5xx, e.g. 503 "over capacity") -> ModelDown at once
- any other error (a wrong key, an unknown model, a bad request) -> ModelFailed ("returned an error")
20-Nov, the company's local model (key_env LOCAL_LLM_API_KEY, lc/llm.py): the same exceptions, each with its own plain
message (llm.LOCAL_*): could not be reached / did not answer within LOCAL_LLM_TIMEOUT / its context is too small
(RequestTooLarge) / busy (a 429 or 503 of that server - no daily or per-minute logic: it is not Groq) / 404 = a
wrong model name or address / any other error.
A streamed reply (the final answer on the streamed Ask page) follows the same rules until its first piece is
shown; an error after that is StreamBroken (the answer step then shows the rows without a summary).
"""
import logging
import re
from dataclasses import dataclass, field

import openai

from .. import question_notes
from ..rag import agent
from . import chains, llm

log = logging.getLogger(__name__)

CHAINS = {"sql": chains.sql_chain, "rewrite": chains.rewrite_chain, "answer": chains.answer_chain,
          "route": chains.route_chain, "docs": chains.docs_chain, "general": chains.general_chain}


@dataclass
class LcRequest:
    """One AI call: which chain, and the values its prompt template needs. For 'sql', retries = the earlier
    tries of this question as LangChain messages - the AI's reply (AIMessage), then what was wrong with it
    (HumanMessage, RETRY_PROMPT); the graph's retry step (graph.py) adds them after every failed try."""
    chain: str                                   # 'sql' | 'rewrite' | 'answer' | 'route' | 'docs' | 'general'
    values: dict
    retries: list = field(default_factory=list)
    # an SQL request with the ML help (an old ML Insights chat, 09-Dec also the Assistant's ML question asked again):
    # the backup model's own documents, count, schema and smallest_schema
    # (graph.pick_schema; for_backup swaps them in); the backup's answer request: {"smallest": a function giving its
    # smallest values} (agent.explain). {} = any other request
    backup: dict = field(default_factory=dict)

    def inputs(self):
        """The template's inputs: the values, plus the earlier tries for the SQL chain (and for an answer the app's
        answer check sent back once: its first answer + the correction, answer_verify.py).
        20-Nov: an SQL / answer request also gets the question's notes the app works out first ("this year" = the FY
        of today with its code, the last 3 complete sales months ...; question_notes.py) - none needed: as before."""
        values = question_notes.with_notes(self.chain, self.values)
        if self.chain != "sql" and not self.retries:
            return dict(values)
        return {**values, "retries": list(self.retries)}


BACKUP_SQL_NOTES = 2           # notes pieces the backup's SQL request keeps (the main model gets agent.TOP_K = 5)
NOTES_BREAK = "\n\n---\n\n"    # how graph.pick_schema joins the notes pieces


def for_backup(request, smallest=False):
    """The request cut to fit the backup model's smaller free tier (tokens a minute).
    18-Nov (question 118): the SQL request is ~6,400 tokens (the rules ~2,950, the schema, five notes pieces) and
    the backup adds 1,000 for its reply - more than the backup may take in a minute, so Groq refused it at once and
    the question ended with "returned an error" although the backup had all its daily tokens left.
    Only the SQL request is that big: the backup gets the closest BACKUP_SQL_NOTES notes pieces and only the last
    earlier try; smallest=True (after Groq still said too large) keeps one piece and leaves out the chat's earlier
    questions too. Other requests are given back as they are (the answer call already sends the backup fewer rows).
    18-Nov (question 124): a request with the ML help (request.backup) gets its own cut instead - one ML note and only

    the ml_ tables the question picks (agent.backup_ml_hits / backup_ml_schema); smallest: the picked tables only.
    18-Nov: an answer request may bring its smallest values too (request.backup["smallest"], a function - agent.explain:
    fewer rows and only the app's facts); smallest=True sends those."""
    if request.chain != "sql":
        smaller = request.backup.get("smallest") if smallest else None
        return LcRequest(request.chain, smaller(), retries=list(request.retries)) if smaller else request
    values = dict(request.values)
    if request.backup:
        values.update(documents=request.backup["documents"], count=request.backup["count"],
                      schema=request.backup["smallest_schema" if smallest else "schema"])
    else:
        pieces = [piece for piece in str(values.get("documents") or "").split(NOTES_BREAK) if piece.strip()]
        keep = 1 if smallest else BACKUP_SQL_NOTES
        if len(pieces) > keep:
            values["documents"], values["count"] = NOTES_BREAK.join(pieces[:keep]), keep
    if smallest:
        values["earlier"] = ""
    return LcRequest(request.chain, values, retries=list(request.retries[-2:]))  # the last try: reply + problem


# a context-length error of a request that is too big for the model (OpenAI-style: "context_length_exceeded",
# "maximum context length is ... tokens"; 20-Nov, local servers: llama.cpp "exceeds the available context size"
# (exceed_context_size_error), LM Studio "context overflow")
TOO_LONG = re.compile(r"context.length|context.size|context window|maximum context|context overflow", re.I)


def chat(request, max_tokens, effort, model=None, on_token=None, key_env=llm.KEY, switch=False):
    """One AI call through the request's chain -> (reply text, total tokens or None, True when the reply
    stopped at max_tokens). The main Groq model waits and retries on a per-minute rate limit (429); every other
    error raises (the rules above) and agent._ask_models moves on to the next model of the chain.
    on_token = the reply is streamed (the streamed Ask page): each piece of text goes to on_token while it is
    written. Until the first piece the rules above apply as they are; a failure after it raises StreamBroken.
    key_env = the .env setting of the Groq key to use (19-Nov: GROQ_API_KEY_2 for the second key -
    ChainModel.key_env). switch=True (19-Nov): the other Groq key may take this call at once, so a per-minute limit
    is not waited for - MinuteLimit (with minute_reset's seconds) is raised instead."""
    model = model or agent.model_name()
    local = key_env == llm.LOCAL_KEY     # 20-Nov: the company's local model - its own plain messages
    waits = not local and model == agent.model_name()  # only the main Groq model (either key) waits a minute limit
    attempt = 0
    while True:
        attempt += 1
        # no key -> AIUnavailable
        chain = CHAINS[request.chain](llm.make_llm(model, max_tokens, effort, key_env=key_env))
        try:
            message = chain.invoke(request.inputs()) if on_token is None else _streamed(chain, request, on_token)
            text, tokens, cut_off = chains.reply_info(message)
            _log_usage(request.chain, message, model)
            return text, tokens, cut_off
        except openai.RateLimitError as exc:
            if local:  # a local server has no Groq limits: a 429 just means it is busy
                log.warning("The local model %s said it is busy (429)", model)
                raise agent.ModelBusy(llm.LOCAL_BUSY) from None
            if agent.DAILY_LIMIT.search(str(exc)):  # e.g. "tokens per day (TPD): Limit 200000, Used ..."
                log.warning("Daily limit reached for %s", model)
                raise agent.DailyLimitReached(model) from None
            if switch:  # the other Groq key is asked now: no waiting
                log.warning("Per-minute limit of %s (%s) - the other Groq key is asked at once", model, key_env)
                raise agent.MinuteLimit(minute_reset(exc)) from None
            if not waits:
                log.warning("Per-minute limit of %s - the next model is tried", model)
                raise agent.ModelBusy() from None
            wait = agent._retry_after(exc)
            if attempt > agent.RATE_LIMIT_RETRIES or wait > agent.MAX_WAIT_SECS:
                log.warning("Groq rate limit: giving up (wait asked: %.0f s)", wait)
                raise agent.ModelBusy() from None
            log.warning("Groq rate limit: waiting %.1f s (retry %s)", wait, attempt)
            agent._wait(wait)
        except openai.APITimeoutError:  # a hanging call: the next model, not another wait
            log.warning("%s did not answer in time", model)
            slow = llm.LOCAL_SLOW.format(secs=llm.local_timeout()) if local else None
            raise agent.ModelDown(message=slow) from None
        except openai.APIConnectionError:  # network (a local server: refused, a wrong address / name)
            if attempt >= 2:
                if local:
                    log.warning("The local model could not be reached at %s", llm.LOCAL_URL)
                raise agent.ModelDown(message=llm.LOCAL_DOWN if local else None) from None
            agent._wait(3)
        except openai.InternalServerError as exc:  # 500 / 502 / 503 / 504: busy or down at the provider
            log.warning("%s is busy or down (%s)", model, exc.status_code)
            if local and TOO_LONG.search(str(exc)):  # some local servers say "context" with a 500
                raise agent.RequestTooLarge(llm.LOCAL_TOO_SMALL) from None
            down = _local_message(exc) if local else None
            raise agent.ModelDown(busy=exc.status_code == 503, message=down) from None
        except openai.APIStatusError as exc:  # 400 / 401 / 404 / 413 ...: retrying the same will not help
            if exc.status_code == 413 or TOO_LONG.search(str(exc)):  # a smaller request may go
                log.warning("Request too large for %s (%s)", model, exc.status_code)
                raise agent.RequestTooLarge(llm.LOCAL_TOO_SMALL if local else None) from None
            log.warning("%s error %s: %s", model, exc.status_code, str(exc)[:300])
            raise agent.ModelFailed(_local_message(exc) if local else None) from None
        except openai.OpenAIError as exc:
            log.warning("%s error: %s", model, str(exc)[:300])
            raise agent.ModelFailed(llm.LOCAL_ERROR.format(status="no answer") if local else None) from None


def _local_message(exc):
    """The plain message of the local model's HTTP error (20-Nov): 404 = a wrong model name or address, 401 / 403 =
    the key, 503 = busy, else "returned an error (<status>)"."""
    status = getattr(exc, "status_code", None)
    if status == 404:
        return llm.LOCAL_NOT_FOUND
    if status in (401, 403):
        return llm.LOCAL_BAD_KEY.format(status=status)
    if status == 503:
        return llm.LOCAL_BUSY
    return llm.LOCAL_ERROR.format(status=f"HTTP {status}" if status else "no answer")


# Groq's x-ratelimit-reset-* headers: '7.66s', '2m59.56s', '500ms'
_DURATION = re.compile(r"(?:(\d+)m(?!s))?(?:([\d.]+)(ms|s))?")


def minute_reset(exc):
    """Seconds until a Groq key's per-minute limit lets a call through again (19-Nov: how long that key rests after
    the call moved to the other key): the retry-after header or "try again in 7.5s" (agent._retry_after), else the
    x-ratelimit-reset-tokens header, else agent.MINUTE_RESTING_SECS - at least 1 s, at most MINUTE_RESTING_SECS."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}
    if headers.get("retry-after") or re.search(r"try again in", str(exc), re.I):
        secs = agent._retry_after(exc)
    else:
        match = _DURATION.fullmatch(str(headers.get("x-ratelimit-reset-tokens") or "").strip())
        try:
            secs = (int(match.group(1) or 0) * 60 + float(match.group(2) or 0) / (1000 if match.group(3) == "ms" else 1)
                    if match else 0.0)
        except ValueError:  # e.g. '1.2.3s'
            secs = 0.0
        secs = secs or agent.MINUTE_RESTING_SECS
    return min(max(secs, 1.0), agent.MINUTE_RESTING_SECS)


def _streamed(chain, request, on_token):
    """The chain's reply streamed piece by piece (ChatOpenAI with stream_usage, so the last pieces still carry
    Groq's token count of the whole reply) -> the whole reply as one message, with that count once. Each piece
    of text goes to on_token as it arrives.
    An error before the first piece is raised as it is (chat()'s rules: wait, retry, the backup model); after it
    the user has seen part of the reply, so it becomes StreamBroken."""
    message, shown, usage = None, False, None
    try:
        for piece in chain.stream(request.inputs()):
            message = piece if message is None else message + piece
            # the count of the whole reply: 03-Nov, Groq sent it twice at the end and adding the pieces up counted
            # the answer's tokens double - the last count is the one kept
            usage = getattr(piece, "usage_metadata", None) or usage
            text = piece.content if isinstance(piece.content, str) else ""
            if text:
                shown = True
                on_token(text)
    except Exception:
        if shown:
            log.warning("Groq stream broke after the first piece of the reply (%s)", request.chain)
            raise agent.StreamBroken() from None
        raise
    if message is None:  # an empty stream: no reply at all
        raise agent.AIUnavailable(agent.AI_ERROR)
    message.usage_metadata = usage
    return message


def _log_usage(chain, message, model=""):
    """Log the tokens of one call (the free tiers have daily limits)."""
    usage = getattr(message, "usage_metadata", None) or {}
    details = usage.get("output_token_details") or {}
    log.info("AI tokens (%s, %s): prompt %s, completion %s (reasoning %s), total %s", chain, model,
             usage.get("input_tokens", "?"), usage.get("output_tokens", "?"), details.get("reasoning", "?"),
             usage.get("total_tokens", "?"))

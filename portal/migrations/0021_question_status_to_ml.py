# 23-Nov: an ML question asked in the Assistant is sent to ML Insights (status 'to_ml'; only the choices change)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0020_question_chart_columns'),
    ]

    operations = [
        migrations.AlterField(
            model_name='question',
            name='status',
            field=models.CharField(choices=[('ok', 'Answered'), ('docs', 'From documents'), ('nodata', 'No data'), ('general', 'General answer'), ('refused', 'Refused'), ('to_ml', 'Ask in ML Insights'), ('error', 'Failed'), ('memory', 'Saved to memory')], default='ok', max_length=10),
        ),
    ]

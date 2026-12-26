from django.db import migrations, models


def forwards(apps, schema_editor):
    Task = apps.get_model("tasks", "Task")
    Task.objects.filter(priority="normal").update(priority="medium")
    Task.objects.filter(status="done").update(status="completed")


def backwards(apps, schema_editor):
    Task = apps.get_model("tasks", "Task")
    Task.objects.filter(priority="medium").update(priority="normal")
    Task.objects.filter(status="completed").update(status="done")


class Migration(migrations.Migration):
    dependencies = [("tasks", "0001_initial")]
    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="task",
            name="status",
            field=models.CharField(
                choices=[
                    ("todo", "Todo"),
                    ("in_progress", "In progress"),
                    ("in_review", "In review"),
                    ("completed", "Completed"),
                    ("cancelled", "Cancelled"),
                ],
                default="todo",
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="task",
            name="priority",
            field=models.CharField(
                choices=[
                    ("low", "Low"),
                    ("medium", "Medium"),
                    ("high", "High"),
                    ("urgent", "Urgent"),
                ],
                default="medium",
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="task",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    status__in=["todo", "in_progress", "in_review", "completed", "cancelled"]
                ),
                name="task_status_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="task",
            constraint=models.CheckConstraint(
                condition=models.Q(priority__in=["low", "medium", "high", "urgent"]),
                name="task_priority_valid",
            ),
        ),
    ]

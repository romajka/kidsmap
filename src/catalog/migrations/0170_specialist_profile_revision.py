import catalog.models.specialist_profile_revision
import catalog.private_storage
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('catalog', '0169_specialist_home_featured'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SpecialistProfileRevision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('base_updated_at', models.DateTimeField()),
                ('version', models.PositiveIntegerField(default=0)),
                ('payload', models.JSONField(default=dict)),
                ('photo', models.FileField(blank=True, storage=catalog.private_storage.SpecialistPrivateStorage(),
                    upload_to=catalog.models.specialist_profile_revision.revision_photo_path)),
                ('portrait_only', models.BooleanField(default=False)),
                ('submitted_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('moderation_note', models.TextField(blank=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('specialist', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                    related_name='profile_revision', to='catalog.specialist')),
            ],
        ),
    ]

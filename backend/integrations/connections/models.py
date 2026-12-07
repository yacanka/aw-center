from django.conf import settings
from django.db import models


class PersonalIntegrationConnection(models.Model):
    """One versioned credential slot per user and supported provider."""

    class State(models.TextChoices):
        DISCONNECTED = "disconnected"
        CHECKING = "checking"
        CONNECTED = "connected"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    provider = models.CharField(max_length=16)
    state = models.CharField(max_length=16, choices=State.choices, default=State.DISCONNECTED)
    version = models.PositiveBigIntegerField(default=0)
    ciphertext = models.TextField(blank=True, editable=False)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "provider"], name="integrations_unique_personal_connection")
        ]

# imports EVERY models.py
# Import every sqlalchemy model here.
# Keep this file simple no logic

from backend.shared.models import (
    User,
    Crop,
    Region,
)
from  backend.users.models import (
    UserPhone   # noqa: F401
)

from backend.auth.models import (
    UserCredential,
    OtpCode,
    PasswordResetToken,
    RefreshToken,
)
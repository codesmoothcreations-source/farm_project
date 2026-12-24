"""
Import every SQLAlchemy model here so Alembic's autogenerate sees the
full metadata. Keep this file free of logic — imports only.

Import order: logical groups (shared → auth → profiles → supply →
commerce → payments → messaging → streaming). Order doesn't matter for
Alembic but readability helps when scanning for "is X imported?".
"""

# Shared / reference
from backend.shared.models import (  # noqa: F401
    Crop,
    Region,
    User,
)

# Auth
from backend.auth.models import (  # noqa: F401
    OTPCode,
    PasswordResetToken,
    RefreshToken,
    UserCredential,
)

# Users — phones
from backend.users.models import UserPhone  # noqa: F401

# Role profiles
from backend.farmers.models import Farm, FarmerProfile  # noqa: F401
from backend.buyers.models import BuyerProfile, SavedListing  # noqa: F401
from backend.transporters.models import TransporterProfile  # noqa: F401

# Supply — listings
from backend.listings.models import Listing, ListingImage  # noqa: F401

# Commerce — orders + shipments (Phase 5)
from backend.orders.models import Order, OrderStatusHistory  # noqa: F401
from backend.shipments.models import (  # noqa: F401
    Shipment,
    ShipmentHandoffCode,
    ShipmentItem,
    ShipmentStatusHistory,
)

# Payments — Phase 6
from backend.payments.models import (  # noqa: F401
    Payment,
    Payout,
    WebhookEvent,
)

# Messaging — enquiries
from backend.enquiries.models import Enquiry, EnquiryMessage  # noqa: F401

# Streaming — livestreams
from backend.livestreams.models import (  # noqa: F401
    Livestream,
    LivestreamComment,
    LivestreamRecording,
    LivestreamViewerSession,
)

# Reports — Phase 7
from backend.reports.models import PayoutStatement, Receipt  # noqa: F401

# Reviews — Phase 8
from backend.reviews.models import Review  # noqa: F401

# Notifications — Phase 9
from backend.notifications.models import Notification  # noqa: F401

# Admin audit — Phase 9
from backend.admin.models import AuditLog  # noqa: F401
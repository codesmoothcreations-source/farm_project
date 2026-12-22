# imports EVERY models.py
# Import every sqlalchemy model here.
# Keep this file simple no logic

from backend.shared.models import (     # noqa: F401
    User,   
    Crop,   
    Region, 
)

from backend.auth.models import (   # noqa: F401
    UserCredential,
    OTPCode,
    PasswordResetToken,
    RefreshToken,
)

from  backend.users.models import UserPhone   # noqa: F401
from backend.farmers.models import FarmerProfile, Farm  # noqa: F401
from backend.buyers.models import BuyerProfile, SavedListing  # noqa: F401
from backend.transporters.models import TransporterProfile  # noqa: F401

# Livestreaming, enquiry models
from backend.listings.models import Listing, ListingImage   # noqa: F401
from backend.enquiries.models import Enquiry, EnquiryMessage    # noqa: F401
from backend.livestreams.models import (    # noqa: F401
    Livestream,
    LivestreamComment,
    LivestreamRecording,
    LivestreamViewerSession,
)
# ADD these imports:
from backend.orders.models import Order, OrderStatusHistory  # noqa: F401
from backend.shipments.models import (      # noqa: F401
    Shipment,
    ShipmentItem,
    ShipmentStatusHistory,
    ShipmentHandoffCode,
)
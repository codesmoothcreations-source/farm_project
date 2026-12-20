from enum import Enum

# Identity eEnum
class UserRole(str, Enum):
    FARMER:str = "farmer"
    BUYER:str = "buyer"
    TRANSPORTER:str = "transporter"
    ADMIN:str = "admin"


class UserStatus(str, Enum):
    ACTIVE:str = "active"
    SUSPENDED:str = "suspended"
    DEACTIVATED:str = "deactivated"


class VerificationStatus(str, Enum):
    UNVERIFIED:str = "unverified"
    PENDING:str = "pending"
    VERIFIED:str = "verified"
    REJECTED:str = "rejected"


# phone and payment
class PhoneType(str, Enum):
    PRIMARY:str = "primary"
    SECONDARY:str = "secondary"
    MOMO_PAYOUT:str = "momo_payout"


class MomoNetwork(str, Enum):
    MTN:str = "mtn"
    TELECEL:str = "telecel"
    AIRTELTIGO:str = "airteltigo"


# Buyer profile
class BuyerType(str, Enum):
    INDIVIDUAL:str = "individual"
    TRADER:str = "trader"
    RESTAURANT:str = "restaurant"
    PROCESSOR:str = "processor"
    RETAILER:str = "retailer"
    OTHER:str = "other"


# Transporter profile
class VehicleType(str, Enum):
    MOTORBIKE:str = "motorbike"
    TRICYCLE:str = "tricycle"
    PICKUP:str = "pickup"
    SMALL_TRUCK:str = "small_truck"
    MEDIUM_TRUCK:str = "medium_truck"
    LARGE_TRUCK:str = "large_truck"
    REFRIGERATED_TRUCK:str = "refrigerated_truck"


# crops and produce
class CropCategory(str, Enum):
    CEREAL:str = "cereal"
    LEGUME:str = "legume"
    TUBER:str = "tuber"
    VEGETABLE:str = "vegetable"
    FRUIT:str = "fruit"
    CASH_CROP:str = "cash_crop"
    SPICE:str = "spice"
    LIVESTOCK:str = "livestock"
    POULTRY:str = "poultry"
    OTHER:str ="other"


class QualityGrade(str, Enum):
    UNGRADED:str = "ungraded"
    GRADE_A:str = "grade_a"
    GRADE_B:str = "grade_b"
    GRADE_C:str = "grade_c"
    MIXED:str = "mixed"


class QuantityUnit(str, Enum):
    KG:str = "kg"
    G:str = "g"
    TONNE:str = "tonne"
    BAG_50KG:str = "bag_50kg"
    BAG_100KG:str = "bag_100kg"
    CRATE:str = "crate"
    BASKET:str = "basket"
    PIECE:str = "piece"
    BUNDLE:str = "bundle"
    BUNCH:str = "bunch"


class DeliveryMethod(str, Enum):
    PICKUP:str = "pickup"
    FARMER_DELIVERY:str = "farmer_delivery"
    TRANSPORTER:str = "transporter"


# Listing process
class ListingStatus(str, Enum):
    DRAFT:str = "draft"
    ACTIVE:str = "active"
    PAUSED:str = "paused"
    SOLD_OUT:str = "sold_out"
    EXPIRED:str = "expired"
    REMOVED:str = "removed"


# Enquiry process
class EnquiryStatus(str, Enum):
    OPEN:str = "open"
    REPLIED:str = "replied"
    ACCEPTED:str = "accepted"
    DECLINED:str = "declined"
    CLOSED:str = "closed"


# Order process
class OrderStatus(str, Enum):
    PENDING:str = "pending"
    ACCEPTED:str = "accepted"
    REJECTED:str = "rejected"
    IN_TRANSIT:str = "in_transit"
    DELIVERED:str = "delivered"
    COMPLETED:str = "completed"
    CANCELLED:str = "cancelled"
    DISPUTED:str = "disputed"


#money
class PaymentStatus(str, Enum):
    INITIATED:str = "initiated"
    PENDING:str = "pending"
    SUCCESS:str = "success"
    FAILED:str = "failed"
    REFUNDED:str = "refunded"


class PayoutStatus(str, Enum):
    PENDING:str = "pending"
    PROCESSING:str = "processing"
    PAID:str = "paid"
    FAILED:str = "failed"
    CANCELLED:str = "cancelled"


# Notifications
class NotificationChannel(str, Enum):
    IN_APP:str = "in_app"
    EMAIL:str = "email"
    SMS: str = "sms"
    PUSH:str = "push"                   # ?


# OTP
class OtpPurpose(str, Enum):
    VERIFY_EMAIL:str = "verify_email"
    VERIFY_PHONE:str = "verify_phone"       # ?
    TWO_FACTOR:str = "two_factor"


# Livesream process
class LivestreamStatus(str, Enum):
    SCHEDULED:str = "scheduled"
    LIVE:str = "live"
    ENDED:str = "ended"
    CANCELLED:str = "cancelled"
    FAILED:str = "failed"


class TransporterAvailability(str, Enum):
    AVAILABLE: str = "available"
    BUSY: str = "busy"
    OFFLINE: str = "offline"


# Shipment lifecycle
class ShipmentStatus(str, Enum):
    AWAITING_TRANSPORTER: str = "awaiting_transporter"
    TRANSPORTER_ASSIGNED: str = "transporter_assigned"
    PICKED_UP: str = "picked_up"
    IN_TRANSIT: str = "in_transit"
    DELIVERED: str = "delivered"
    BUYER_CONFIRMED: str = "buyer_confirmed"
    COMPLETED: str = "completed"
    DISPUTED: str = "disputed"
    CANCELLED: str = "cancelled"


# Handoff code type
class HandoffCodeType(str, Enum):
    PICKUP: str = "pickup"
    DELIVERY: str = "delivery"


# money payee types
class PayeeType(str, Enum):
    FARMER: str = "farmer"
    TRANSPORTER: str = "transporter"


# money statement status
class StatementStatus(str, Enum):
    DRAFT: str = "draft"
    FINAL: str = "final"
    PAID: str = "paid"

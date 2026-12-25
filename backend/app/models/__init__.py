"""ORM model registry (imported by Alembic and app initialization)."""

from backend.app.models.cart import Cart, CartItem
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.conversation import (
    Conversation,
    Message,
    PendingAgentConfirmation,
)
from backend.app.models.order import (
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
)
from backend.app.models.feedback import OrderFeedback
from backend.app.models.group_order import (
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
)
from backend.app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "OrderConfirmation",
    "OrderStatusHistory",
    "OrderFeedback",
    "GroupOrder",
    "GroupOrderMember",
    "GroupOrderItem",
    "Conversation",
    "Message",
    "PendingAgentConfirmation",
]

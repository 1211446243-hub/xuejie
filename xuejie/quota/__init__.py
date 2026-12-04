"""额度账户。接入服务器后，次数可以改成服务端账本，出题页面不用重写。"""

from xuejie.quota.service import QuotaError, add_credits, get_remaining

__all__ = ["QuotaError", "add_credits", "get_remaining"]

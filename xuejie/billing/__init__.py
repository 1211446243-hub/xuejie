"""下单与开通。第一期只做模拟开通，不调用支付 SDK。"""

from xuejie.billing.service import PLANS, simulate_purchase

__all__ = ["PLANS", "simulate_purchase"]

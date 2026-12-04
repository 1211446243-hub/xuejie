"""模型代调的唯一出口。出题、简答评分和连接测试都从这里发请求。"""

from xuejie.model_proxy.client import ChannelError, ModelError, call_model, request_completion

__all__ = ["ChannelError", "ModelError", "call_model", "request_completion"]

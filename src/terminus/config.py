import os

TERMINUS_DIR = os.path.expanduser("~/.terminus")
DEFAULT_DATABASE_DIR = TERMINUS_DIR
TODO_FILE = os.path.join(TERMINUS_DIR, "todos.json")

DEFAULT_MODEL = "deepseek/deepseek-v4-flash-0731"
DEFAULT_PROVIDER = "openrouter"
XAI_PROVIDER = "xai"
DEFAULT_XAI_MODEL = "grok-4.7"
XAI_BASE_URL = "https://api.x.ai/v1"
XAI_API_KEY_ENV = "XAI_API_KEY"

PROVIDER_API_KEY_ENV = {
    DEFAULT_PROVIDER: "OPEN_ROUTER_API_KEY",
    XAI_PROVIDER: XAI_API_KEY_ENV,
}

try:                         # inside Kit
    from .extension import MicroduckChoirExtension  # noqa: F401
except ImportError:          # plain Python (tests): choir.py and server.py still import
    pass

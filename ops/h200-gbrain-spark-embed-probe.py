#!/usr/bin/env python3
import os

os.environ["SHINRAI_EMBED_URL"] = "http://127.0.0.1:8900"
os.environ["SHINRAI_EMBED_BACKEND"] = "spark"
os.environ["SHINRAI_SPARK_EMBED_MODEL"] = "embed"

from shinrai_gbrain.backends import EmbedClient
from shinrai_gbrain.embedding_registry import active_embedding_model

print("registry", repr(active_embedding_model()))
c = EmbedClient()
print("backend", c.backend, "registry_model", c.model_name)
v = c.embed(["cutover probe"])
print("ok", int(v.shape[0]), int(v.shape[1]))

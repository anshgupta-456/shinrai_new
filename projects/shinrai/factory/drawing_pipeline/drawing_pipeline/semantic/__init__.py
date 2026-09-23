"""Spec §5 name for Stage 5 INTERPRET.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every INTERPRET verb is a named function. Call it through `call(name, …)`
or `FUNCTIONS[name]`. A typo is KeyError — never a silent skip.

The vision look is a plugin table (`PLUGINS`). `qwen` is the default row.
Register another row to change the model without editing interpret.
`openai_compat` is not imported here — 0c stays free of HTTP.
"""
from drawing_pipeline.semantic.interpret import interpret
from drawing_pipeline.semantic.plugins import ask, names as plugin_names, register
from drawing_pipeline.semantic.plugins import PLUGINS
from drawing_pipeline.semantic.schema import schema, value_keys
from drawing_pipeline.semantic.skills import bundle, load

FUNCTIONS = {
    "semantic.interpret": interpret,
    "semantic.ask": ask,
    "semantic.schema": schema,
    "semantic.value_keys": value_keys,
    "semantic.plugins": plugin_names,
    "plugins.register": register,
    "skills.load": load,
    "skills.bundle": bundle,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "PLUGINS", "call"]

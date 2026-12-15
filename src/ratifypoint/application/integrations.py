"""Application operations for native client integration."""

from .. import integrations
from ..logging import LogCollector
from ..request.context import RequestContext
from ..request.parameters import IntegrationParams


def install(ctx: RequestContext[IntegrationParams], log: LogCollector) -> str:
    """Install or refresh the requested client's local plugin."""
    message = integrations.install(ctx.params.client, ctx.home)
    log.result("installed")
    return message


def uninstall(ctx: RequestContext[IntegrationParams], log: LogCollector) -> str:
    """Unregister the plugin and keep the user's knowledge."""
    message = integrations.uninstall(ctx.params.client, ctx.home)
    log.result("uninstalled")
    return message

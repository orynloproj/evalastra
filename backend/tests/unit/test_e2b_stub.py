import pytest

from app.env import E2BSandboxRuntime, EnvironmentSpec, SandboxNotConfigured


@pytest.mark.asyncio
async def test_e2b_runtime_raises_not_configured() -> None:
    runtime = E2BSandboxRuntime()
    with pytest.raises(SandboxNotConfigured):
        await runtime.start(EnvironmentSpec(image="unused"))

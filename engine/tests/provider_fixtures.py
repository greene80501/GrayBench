from graybench.contracts import Setting


def fixture_settings(adapter: str) -> tuple[Setting, ...]:
    if adapter != "anthropic-messages":
        return ()
    return (
        Setting(name="max_tokens", value=1024, support="documented", evidence="Fixture output cap"),
    )

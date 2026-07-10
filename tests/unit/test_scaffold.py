import coding_agent_harness


def test_package_exports_version():
    assert isinstance(coding_agent_harness.__version__, str)
    assert coding_agent_harness.__version__

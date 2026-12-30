"""A pytest plugin that copies each test's @pytest.mark.promise("P1") label into the report."""


def pytest_configure(config):
    config.addinivalue_line("markers", "promise(id): the promise this test checks")


def pytest_collection_modifyitems(items):
    for item in items:
        for mark in item.iter_markers("promise"):
            item.user_properties += [("promise", id) for id in mark.args]

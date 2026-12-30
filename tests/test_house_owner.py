"""Whose pairing with the house's Home Assistant it is (native/moy_net/moy_house.h, WHOSE IT IS)."""

import pytest

import test_moy_house as H
from test_moy_house import APP, AWAY, HERE, SPEAKER, UNPAIRED, N, pair, ports, run, states  # noqa: F401

OTHER = APP + 1


@pytest.fixture
def paired(ports):  # noqa: F811
    """APP paired and gone, its key kept."""
    h, typed, _ = pair(ports[0])
    states(h)
    assert N.house_pairing() == H.PAIRED
    N.house_pair_stop()
    return h, typed


def test_another_app_is_not_in_the_house_by_it(ports, paired):  # noqa: F811
    N.house_close(APP)
    assert N.house_open(OTHER, SPEAKER) == 0
    assert N.house_state(OTHER) == UNPAIRED and N.house_takes() == 1
    paired[0].send(42, H.key(3) + H.field(2, H.field(4, "Door")))
    for _ in range(20):
        run()
    assert N.house_read(OTHER, bytearray(1600)) == 0, "a word meant for the first"
    N.house_close(OTHER)
    assert N.house_open(APP, SPEAKER) == 0
    assert N.house_state(APP) in (AWAY, HERE) and N.house_takes() == 0


def test_a_pairing_of_its_own_takes_the_place(ports, paired):  # noqa: F811
    N.house_close(APP)
    assert N.house_open(OTHER, SPEAKER) == 0
    typed = N.house_pair()
    run()
    h = H.House(H.socket.create_connection(("127.0.0.1", ports[0])), typed)
    h.hello()
    h.arrive()
    h.next()
    assert N.house_pairing() == H.PAIRED and N.house_state(OTHER) == HERE
    N.house_pair_stop()
    N.house_close(OTHER)
    assert N.house_open(APP, SPEAKER) == 0
    assert N.house_state(APP) == UNPAIRED


def test_it_goes_with_its_app_alone(ports, paired):  # noqa: F811
    N.house_close(APP)
    assert N.vault_forget("other-app") == 0
    assert N.house_open(APP, SPEAKER) == 0 and N.house_state(APP) in (AWAY, HERE)
    N.house_close(APP)
    assert N.vault_forget(H.NAME.decode()) == 1
    assert N.house_open(APP, SPEAKER) == 0 and N.house_state(APP) == UNPAIRED


def test_a_pairing_from_before_is_moy_home_s(ports):  # noqa: F811
    import moy_evq
    lib = H.moy_http_face._lib()
    assert lib.moy_vault_host_house_was(b"k" * 43 + b"=", b"127.0.0.1") == 1
    assert N.house_open(APP, SPEAKER) == 0 and N.house_state(APP) == UNPAIRED
    N.house_close(APP)
    moy_evq.open(APP + 2, "moyhome")
    try:
        assert N.house_open(APP + 2, SPEAKER) == 0 and N.house_state(APP + 2) == AWAY
    finally:
        N.house_close(APP + 2)
        moy_evq.close(APP + 2)


def test_a_process_of_no_app_has_none(ports):  # noqa: F811
    assert N.house_open(APP + 3, SPEAKER) == -22

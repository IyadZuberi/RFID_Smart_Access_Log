import pytest

import mfrc522
from fakes import FakeChip, FakePin


def make(chip):
    return mfrc522.MFRC522(chip, FakePin(5), FakePin(0))


def test_antenna_and_timer_are_set_up():
    chip = FakeChip()
    make(chip)
    assert chip.regs[0x14] & 0x03 == 0x03          # TxControlReg: both antenna drivers on
    assert chip.regs[0x15] == 0x40                  # 100 % ASK
    assert chip.regs[0x2A] == 0x8D and chip.regs[0x2B] == 0x3E


def test_register_addresses_are_framed_as_the_datasheet_says():
    chip = FakeChip()
    make(chip)
    assert (0x02, 0x0F) in chip.writes              # CommandReg (0x01) << 1, soft reset command 0x0F
    assert all(address & 0x81 == 0 for address, _ in chip.writes)


@pytest.mark.parametrize("version", [0x18, 0x91, 0x92])
def test_version_register(version):
    assert make(FakeChip(version=version)).version() == version


def test_reads_the_uid_of_a_card_in_the_field():
    reader = make(FakeChip(uid=[0x0A, 0x1B, 0x2C, 0x3D]))
    status, bits = reader.request(reader.REQIDL)
    assert status == reader.OK and bits == 16
    status, uid = reader.anticoll()
    assert status == reader.OK
    assert reader.uid_to_string(uid) == "0A:1B:2C:3D"


def test_no_card_means_no_answer():
    reader = make(FakeChip(uid=None))
    status, _ = reader.request(reader.REQIDL)
    assert status != reader.OK


def test_a_wrong_checksum_is_rejected():
    reader = make(FakeChip(uid=[1, 2, 3, 4], bad_checksum=True))
    reader.request(reader.REQIDL)
    status, _ = reader.anticoll()
    assert status == reader.ERR


@pytest.mark.parametrize("error", [0x01, 0x02, 0x08, 0x10])
def test_error_flags_make_the_read_fail(error):
    reader = make(FakeChip(uid=[1, 2, 3, 4], error=error))
    assert reader.request(reader.REQIDL)[0] == reader.ERR


def test_uid_formatting():
    assert mfrc522.MFRC522.uid_to_string([0x0A, 0xFF, 0x00, 0x10, 0x99]) == "0A:FF:00:10"

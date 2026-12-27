from src.queue_room import QueueRoom

ROOMS = ["inbox", "scripting", "critics", "voice", "grade", "preview_ready", "approved", "uploaded", "blocked"]


def test_enqueue_lands_in_inbox(tmp_path):
    room = QueueRoom(path=tmp_path / "qr.json")
    item = room.enqueue("http://xhslink.com/o/97W9tLCpThz", note_id="1f2ffa03c7fe4bbc", style="roblox")
    assert item.room == "inbox"
    assert item.style == "roblox"


def test_move_through_rooms_and_history(tmp_path):
    room = QueueRoom(path=tmp_path / "qr.json")
    room.enqueue("http://xhslink.com/o/97W9tLCpThz", note_id="n1")
    room.move("n1", "scripting")
    room.move("n1", "critics")
    item = room.get("n1")
    assert item.room == "critics"
    assert [h[0] for h in item.history] == ["inbox", "scripting", "critics"]


def test_next_up_priority_then_oldest(tmp_path):
    room = QueueRoom(path=tmp_path / "qr.json")
    room.enqueue("http://xhslink.com/o/a", note_id="a", priority=1)
    room.enqueue("http://xhslink.com/o/b", note_id="b", priority=5)
    room.enqueue("http://xhslink.com/o/c", note_id="c", priority=5)
    assert room.next_up("inbox").note_id == "b"  # higher priority, older of the two 5s
    room.move("b", "scripting")
    assert room.next_up("inbox").note_id == "c"


def test_blocked_room_and_listing(tmp_path):
    room = QueueRoom(path=tmp_path / "qr.json")
    room.enqueue("http://xhslink.com/o/x", note_id="x")
    room.move("x", "blocked")
    assert [i.note_id for i in room.in_room("blocked")] == ["x"]
    assert room.in_room("inbox") == []
    assert "blocked" in room.summary()


def test_invalid_room_rejected(tmp_path):
    room = QueueRoom(path=tmp_path / "qr.json")
    room.enqueue("http://xhslink.com/o/x", note_id="x")
    try:
        room.move("x", "nowhere")
        assert False, "should raise"
    except ValueError:
        pass


def test_persists_across_instances(tmp_path):
    p = tmp_path / "qr.json"
    QueueRoom(path=p).enqueue("http://xhslink.com/o/x", note_id="x", priority=3)
    again = QueueRoom(path=p)
    assert again.get("x").priority == 3
    assert again.get("x").room == "inbox"

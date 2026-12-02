# SmartRemoter-1: YS3604-UC key fob (4 buttons)

Captured on 2026-12-02 from a YoLink Local Hub with `tests/capture_yolink_payloads.py`,
firmware `0430`. Sanitized by the capture script; identifiers are aliased and the
`appEui` is redacted. The model was reported as `YS3604-UC` by
`tests/list_yolink_device_types.py`.

## Files, in order

1. `device_list.json`: the fob's `Home.getDeviceList` entry (type `SmartRemoter`).
2. `http_initial.json`: `SmartRemoter.getState` before any press in this session. It
   already carries an earlier press, `{"keyMask": 0, "type": "LongPress"}`, whose origin
   was not observed; `keyMask` 0 matches no button.
3. `mqtt_0001.json` to `mqtt_0010.json`: one `SmartRemoter.StatusChange` per press, about
   5 seconds apart:

   | File | Physical action | `keyMask` | `type` |
   |------|-----------------|-----------|--------|
   | 0001 | Button 1 short  | 1 | `Press` |
   | 0002 | Button 1 hold   | 1 | `LongPress` |
   | 0003 | Button 2 short  | 2 | `Press` |
   | 0004 | Button 2 hold   | 2 | `LongPress` |
   | 0005 | Button 3 short  | 4 | `Press` |
   | 0006 | Button 3 hold   | 4 | `LongPress` |
   | 0007 | Button 4 short  | 8 | `Press` |
   | 0008 | Button 4 hold   | 8 | `LongPress` |
   | 0009 | Button 1 short (double press, first)  | 1 | `Press` |
   | 0010 | Button 1 short (double press, second, ~0.5 s later) | 1 | `Press` |

4. `http_after_mqtt_0001.json`: `getState` read right after the first press. Its
   `reportAt` and `event` match that press.
5. `http_poll_after_presses.json`: `getState` from a second session about 6 minutes after
   the last press, with no presses in between. It still returns the last press.

## Observations

- `keyMask` is one bit per button (1, 2, 4, 8), not a button number.
- Each press has its own `msgid`, including the two halves of a double press.
- StatusChange payloads carry no `reportAt`; `getState` does, and it tracks the latest press.
- No MQTT reports arrived while the fob was idle (from 06:35:10 to the end of the first
  session, and for the 30 s of the second). How often an idle fob checks in was not
  observed.
- No writes were sent; the fob has no commands.

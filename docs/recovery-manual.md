# Recovery Manual

## Before reboot

1. Validate the registered laboratory VM.
2. Save the session checkpoint.
3. Capture the task baseline.
4. Confirm SSH connectivity.
5. Validate hostname and VM identity.

## Reboot states

- `pending`
- `reboot_requested`
- `waiting_for_ssh`
- `system_ready`
- `validation_started`
- `validation_complete`
- `failed`

## After reboot

The simulator validates:

- SSH availability;
- systemd operational state;
- hostname;
- VM fingerprint;
- persistent task state.

Cleanup runs only after post-reboot validation.

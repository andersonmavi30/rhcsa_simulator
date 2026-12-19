# Persistence Troubleshooting

## VM unavailable

Verify the registered host, network connectivity and SSH keys.

## Hostname mismatch

Stop validation. The VM may be incorrect.

## Fingerprint mismatch

Stop immediately. The simulator rejects the VM.

## Configuration lost

Compare the post-reboot result with the stored baseline.

## Cleanup blocked

Post-reboot validation has not completed.

## Recovery checkpoint

Check:

`data/session_recovery/<session_id>.json`

Recovery files must not be committed to Git.

# Vendor profiles

This directory reserves space for reviewed compatibility records. There are currently no supported vendor binaries and no profile loader. A profile alone cannot make a binary runnable.

For each supported build, record a stable ID, binary SHA256, provider ABI version, host architecture, guest ISA, required libraries and Python ABI, tick frequency, supported memory operations, and the regression evidence. Validate the exact binary and its dependencies before loading. Reject missing, unknown or mismatched builds.

Keep binaries, private SDKs, analysis output, local paths and credentials outside Git. The repository ignores the top-level `vendor/` directory. Store only approved metadata and adapter code in the tracked source tree.

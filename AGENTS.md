# Working on OpenMIB

AI-assisted research is welcome here. Credit human and AI contributions, check claims against primary evidence, and state the limits of each comparison. See [local testing](docs/testing.md) for the read-only tools.

Read [the handoff](docs/handoff.md) before extending coverage. Preserve Vespera's credit and keep mib-recomp as a separate reference. Keep the native library independent of platform wrappers and generated code.

Use an external build directory. Keep retail inputs read-only. Keep all game files, extracted text, derived assets, generated translations, binaries, captures, logs and machine paths outside Git. The edition hashes, file counts, offsets, hand-written code and synthetic tests belong here.

Run the CMake build and CTest on synthetic inputs. For changed format behavior, compare both pinned editions when available. Record which checks actually ran. Describe inferred fields and limits explicitly. Separate source agreement, trace agreement, per-call equivalence and interactive playability.

# Simulator implementation

This Python package is the authoritative asynchronous simulator.
[Core](core/) contains the event-driven robot shell and scheduler,
[comms](comms/) contains message delivery and channel models,
[algorithms](algorithms/) contains allocator implementations, and
[metrics](metrics/) exports observations. The separate motion-free,
strict-round pre-allocation implementation lives under
[experiments](../experiments/cv_preallocation_convergence_v2/preallocation_sim/).
See the [architecture guide](../docs/ARCHITECTURE.md).

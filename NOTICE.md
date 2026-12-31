# Source provenance

Switch adaptation for version 0.7.1, modified on 2026-12-31.

The repository contains build rules, source transformations, additional
implementation code and tests. Running the preparation step uses the
following exact upstream revisions.

- [THPS4-Port-Android by UnknuwProjects](https://github.com/UnknuwProjects/THPS4-Port-Android/tree/b0a0e4286fbb016f7eff8d8e394d1df532b145c8)
  supplies the title configuration and game hooks. This port selects the
  hooks required for the Xbox game and replaces Android-specific setup.
  [Upstream GPL v3](https://github.com/UnknuwProjects/THPS4-Port-Android/blob/b0a0e4286fbb016f7eff8d8e394d1df532b145c8/LICENSE).
- [XboxXBERecomp by UnknuwProjects](https://github.com/UnknuwProjects/XboxXBERecomp/tree/1ee7d18290fae42e9c1e10c4fc73c3e6c6e8cb12)
  provides the host recompiler and XDK 4928 support. The port adapts device
  state, command submission, memory aliases and storage.
  [Fork license](https://github.com/UnknuwProjects/XboxXBERecomp/blob/1ee7d18290fae42e9c1e10c4fc73c3e6c6e8cb12/LICENSE)
  and [original SDK license](LICENSE-MIT), copyright (c) 2026 TGP482.
- [fnr3-nx by xsaja](https://github.com/xsaja/fnr3-nx/tree/b6e78c2cfe7d75870e8e2458c9a6920f59e00dea)
  provides the Switch host, deko3d renderer, Xbox runtime, host harness
  and third-party build sources. The port adapts rendering, input, file
  handling, audio, shader selection and the validation harness to THPS4.
  [Upstream GPL v3](https://github.com/xsaja/fnr3-nx/blob/b6e78c2cfe7d75870e8e2458c9a6920f59e00dea/LICENSE)
  and [third-party notices and lineage](https://github.com/xsaja/fnr3-nx/blob/b6e78c2cfe7d75870e8e2458c9a6920f59e00dea/LICENSES.txt).

Keep the applicable upstream notices with any source you redistribute.
The dependency script checks out upstream sources separately under
`refs/`. The port license does not cover proprietary game files, the
program translated from a local Xbox executable or third-party trademarks.

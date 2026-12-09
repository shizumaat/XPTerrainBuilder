"""THE GROUNDSIDE EARTHWORK PASS, PROTOTYPE (lane learth1; design
``scratch-learth/earthwork-prototype-20261209.md``): an OFFLINE post-pass on
a control replay's emitted patch that replaces the late cells and bank
regions (domain E0) with one grid solve -- feasibility envelope (two
cap-length sweeps), conflict table, one QP with slope caps per edge class
-- and writes an arm patch whose domain faces are a TIN of the solve.

No production module imports this package and it imports production
modules read-only.  Modules: ``domain`` (patch, domain, grid, stations,
road corridors), ``sweeps`` (edge caps, cones, conflict table), ``qp``
(the OSQP solve), ``tin`` (quadtree faces + bands, patch / sidecar
writer), ``measure`` (rows M3-M5 on the arm), ``run`` (the CLI)."""

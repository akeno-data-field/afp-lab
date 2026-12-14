# Managed elevation data for coverage

This document describes the elevation part of the current managed workflow.
For the four-role regional composition and classification acquisition see
[regional environment profiles](regional-environment.md). For the current
quality policy and prepared-data caches see [Clamp and incremental preparation](managed-clamp-cache.md).

The elevation acquisition AOI is the selected source node's coverage radius
bounding box with 20 m padding. For a selected regional profile, paired elevation
assets are independent of prediction grid spacing, RF profile and propagation
model. The model controls whether selected classification data is also prepared.
Native raster resolution is unchanged.

## Normal use

Choose a paired regional source in the Environment panel. The source choice is
stored in the Field's planner metadata. On a single-radio coverage run or a
four-model **coverage** comparison, the Planner checks the source catalogue and
existing Explorer download receipts. Alternatively, inspect the current coverage
AOI with the coverage tool's acquisition-status button, without calculating.

- Counts of cached versus published candidate DEM/DSM files are shown separately.
- Same-ID, unambiguous DEM/DSM pairs are the units eligible for automatic preparation.
- The union of candidate and cached bounding rectangles is shown relative to the
  requested bounding box. This is a footprint estimate, not valid-pixel coverage.
- A cached candidate has a matching receipt and file size; its SHA-256 is checked
  before use. A published index may be incomplete. NoData and model ambiguity
  remain unknown rather than being filled with invented values.
- For missing pairs, choose to download missing files (explicit terms and quality
  consent), use complete cached pairs only, or stop. In offline mode only cached
  pairs identified by cached indexes can be used. No elevation asset is downloaded
  in cached-only mode. The source index itself may have been fetched during check.
- Source index responses are cached by full source-profile hash and URL. Their
  age and warnings are shown; an explicit refresh is available online.
- When all candidates are cached, published footprints cover the AOI, there are
  no warnings or unmatched assets, selected classification units are available,
  and the same regional profile, provider selection and quality policy were
  previously confirmed in the Field, preparation continues without another
  decision dialog. A corrupted cache cannot silently become a partial run.

The standard policy for new managed revisions is Clamp (`clamp-v1`), independent
of source identity. The user can select limited Clamp or Strict; a previously
registered fixed revision retains its policy. The underlying provider's paired
relative-height review is retained;
absolute vertical-reference alignment is not inferred. If a provider lacks the
paired review metadata, use the existing Explorer's expert/manual workflow.

## Storage and provenance

`environment-data/_explorer/receipts` and `blobs` remain the shared original asset
cache. Managed source indexes and immutable snapshot lookup keys live under
`_explorer/managed-index` and `_explorer/managed-snapshots`.

The snapshot key contains the source profile, selected paired assets, original
SHA-256s and quality policy. An existing matching verified revision is reused;
otherwise the managed preparation pipeline builds a revision under the stable
source ID without user naming. Pair descriptors, normalized TIFFs and quality
evidence are cached separately; hard links share unchanged immutable files
where supported, with copy fallback. See [prepared cache](managed-clamp-cache.md). Reports still contain the exact
registered revision, model and input snapshot. Changing the coverage radius or
base does not change earlier reports. A different asset set can require new preparation work, but unchanged verified
assets and policy-specific quality results can be reused. Existing original
assets are not re-downloaded merely because the AOI changes.

The previous manual registry and existing caches are not deleted. This is not a
migration of old Field/result files. A fixed-revision mode remains available for
custom rasters. GSI terrain retains its previous on-demand cache mechanism. This
first change is scoped to coverage (including four-model coverage comparison);
network-plan and measured-coordinate prediction continue using the selected
concrete registered revision. Classification preparation is now provided by the regional workflow. Automatic
cache eviction/pruning and missing-data map styling are not included.

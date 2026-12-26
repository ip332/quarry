# Quarry #145 — External binary layout feasibility

**Stage A · 26 December 2026 · Independently reviewed and approved · See §13**

## 1. Executive summary

**Reuse existing byte utilities where their contracts fit. Investigate alternative B, a small optional generic capability. Retain application ownership (E) if sharing cannot be justified.** No provider, interface or implementation is selected.

Quarry can already read a whole big-endian integer from caller memory without parsing a record. It cannot, through an identified supported operation, interpret an arbitrary signed ten-bit field inside that integer or replace just those bits with a guarantee that failure leaves the destination unchanged. Applications can supply the missing arithmetic today. The important question is whether sharing its checks and portability obligations justifies maintaining another public surface.

Two unrelated fictional workloads share a bounded operation despite different locations, ordering and application rules. That is enough to justify examining the narrow boundary. It does not establish demand for a layout language, interpreter or new generator. **BRF and QBS can remain unchanged.** No linked cost or speed benefit has been demonstrated for external processing.

|Operation|What it means|Responsibility|
|---|---|---|
|BRF serialization and deserialization|Produce or validate Quarry framing, presence, scalar slots and variable payloads.|Existing Quarry record runtimes.|
|Store a layout definition|Encode ordinary values such as a position, width and order label in a model record.|Existing schema and record support. The model owner defines what the values mean.|
|Interpret external bytes|Apply an independently specified location and significance order to an unrelated span. The span need not have a Quarry header.|Currently application logic with partial scalar reuse. Generic arithmetic is a candidate for review.|
|Apply semantics|Decide whether a result is meaningful, which transformation to apply, when to publish it and what to do on failure.|Application or domain project. Neither storage nor bit extraction determines policy.|

**Evidence labels.** Verified means inspected source, documentation or a GitHub record. Historical results are attributed reports, not reruns. Worked examples and resource estimates are analytical. Deployment claims without final binaries remain hypotheses. All experiments and measurements below are proposals only.

## 2. Reviewed repositories and pinned revisions

|Pin|Authoritative record|Status at review|
|---|---|---|
|Q|[ip332/quarry main](https://github.com/ip332/quarry/tree/38ec710250e2bbcd4834749794c657684d14fb9a) · `38ec710250e2bbcd4834749794c657684d14fb9a`|[Issue #145](https://github.com/ip332/quarry/issues/145) open. Stage A approved. Stage B authorized for a design proposal only. [PR #144](https://github.com/ip332/quarry/pull/144) merged, [#143](https://github.com/ip332/quarry/issues/143) closed. [#142](https://github.com/ip332/quarry/issues/142) open, experimental Stage B paused per owner.|
|V|[VehicleSignalsFramework main](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/tree/b8d28064a0652ea714c159d6bc12a90afb72f6a6) · `b8d28064a0652ea714c159d6bc12a90afb72f6a6`|[PR #18](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/pull/18) merged. [#8](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/issues/8) open, [Stage A assessment](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/blob/b8d28064a0652ea714c159d6bc12a90afb72f6a6/docs/quarry-capabilities-and-runtime-boundary.md) approved. Stage B requires separate permission. [#7](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/issues/7) closed, [verification strategy](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/blob/b8d28064a0652ea714c159d6bc12a90afb72f6a6/docs/verification-and-ci-strategy.md) on main. [#4](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/issues/4) and [#10](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/issues/10) open.|

All Quarry paths and test references below resolve at Q unless a historical revision is explicit. Pins identify source, not a claim of availability in a particular installed release. GitHub issue state is a snapshot.

**Review basis.** Q `CONTRIBUTING.md`, `CLAUDE.md`, `docs/principles.md`, `docs/distribution-model.md`, `docs/specifications/` (binary record format, Quarry binary schema, schema language, configuration and code identity, bitfield study), `runtime_c/README.md`, `runtime/README-generic-c-runtime.md`, `compiler/backend_c/README.md`, build files, headers, implementations and tests below. The legacy overview predates the shared typed and dynamic generic readers. Current contracts and source take precedence for capability claims. Preserve compiler/runtime separation, C99 compatibility, generated-code epochs and wire compatibility.

The review used GitHub records and source snapshots checked against Q. No experimental branch was needed. No compilation, test execution, benchmark, implementation or device access was performed. No upstream fixtures were used.

## 3. Independent non-automotive use cases

These are original paper examples. They establish plausible shared requirements, not adoption by equipment vendors. Hex pairs are bytes in memory order.

### S — Fixed register snapshot from a laboratory light sensor

A controller has already copied two ordinary bytes, `B6 D3`, into stable RAM. The fictional instrument specifies a big-endian word. Bits 13 down to 4 form a signed ten-bit adjustment, with bit 0 the least significant bit of the word. Other bits have separate owners.

- **Independent expectation.** Removing the bottom nibble leaves B6D. Removing the two top flags leaves 36D, or 877. Ten-bit two’s complement gives 877 − 1024 = **−147**. Replacing the adjustment with −2 in a writable shadow image gives the ten-bit pattern 3FE. Retaining the high two bits and final nibble gives **BF E3**. The original snapshot remains read-only.
- **Generic need.** Whole-word ordering, bounded subfield interpretation, signed range and selective replacement. A one-byte shadow or value +512 must fail without changing any byte. A full-word big-endian read alone is useful here.
- **Application need.** Decide whether flags invalidate the sample, which calibration applies and whether the shadow may be committed. Reading a device, clearing a latch, bus order, interrupt coordination and write permissions belong to the driver. A memory update guarantee provides no device transaction guarantee.
- **Resources and knowledge.** Position, order, width and sign are fixed at build time. Bytes, valid length, revision confirmation and calibration state arrive at runtime. Assume a small controller, no heap, a caller-provided shadow and no reason to retain a schema. Verify that generic overhead is competitive with a constant expression before adopting it.
- **Quarry fit.** The existing unsigned reader can supply the word. Caller logic must isolate the field, enforce fit and preserve neighbors. An optional BRF output could archive results independently. No schema parser is needed for this operation.

### T — Variable-width compact telemetry in an archive concentrator

An offline collector processes a stream of fictional compressed sample blocks. A separately validated session directory supplies starting position and width for each channel. Bytes arrive in stream order, most significant bit first within each byte. No host word or register map is implied.

- **Independent expectation.** In `D3 6A 90`, the first three bits are a prefix. Take the next eleven bits as unsigned, most significant first. The last five bits of D3 are 10011 (19), followed by the first six of 6A, 011010 (26). The result is 19 × 64 + 26 = **1242**. Clearing only this channel in a separate editable block preserves the prefix, the last two bits of 6A and the following byte, giving **C0 02 90**.
- **Generic need.** Validate a runtime location against the available span, assemble an unsigned result without alignment assumptions and permit a bounded correction that preserves the other channels. An eleven-bit value of 2048 cannot fit. A read needs two bytes here, never a speculative third.
- **Application need.** Validate the directory and channel permissions, resolve overlaps, interpret missing codes, apply time and unit conventions, maintain sequence and recompute any block integrity metadata. No packet transport, file I/O or directory language belongs to a binary primitive.
- **Resources and knowledge.** Stream convention and maximum supported integer width are known at build time. Positions, widths, record extent and channel count vary at runtime. Assume input windows in caller memory, bounded scratch and no full-block copy per sample. Specializing one fixed channel would fail to cover this workload.
- **Quarry fit.** Existing arrays could store directory values and bytes could hold blocks. Reading those values does not apply them. Whole-byte utilities help on aligned channels. Unaligned processing and checked corrections remain uncovered.

### Contrast and control

A third, simpler case is a two-byte big-endian batch count `12 34` at a known byte boundary in an industrial log. It means 18 × 256 + 52 = **4660**. Existing scalar access is sufficient with valid buffer and length. A little-endian declaration for those bytes instead means **13330**. A consumer must explicitly account for that difference. A requirement for only the first case would justify no enhancement.

S has compile-time geometry and low tolerance for overhead. T has runtime geometry and high variability. Their intersection is checked access to a bounded subset of ordinary bytes. Device semantics, directory processing and even a common persisted layout representation are outside that intersection.

## 4. Existing Quarry capability inventory

**Verified at Q.** Public header visibility and supported use are different questions. `docs/distribution-model.md` lists the C byte header as public SDK material. `runtime_c/README.md` describes it as legacy primitives. Current generated bindings require the typed codec. No general external-layout compatibility promise was found.

In this table H = `include/quarry/runtime_c/`, R = `runtime_c/` and Tst = `tests/runtime_c/`. Names in the test column identify reviewed coverage, not new results.

|ID and path, symbol|Interface and preconditions|Relevance and limit|Existing evidence|
|---|---|---|---|
|1 · H `binary_record.h` lines 97–173, 209–348 · `quarry_c_reader_init`, `quarry_c_writer_init`, `quarry_c_read_u16`, `quarry_c_write_u16`, signed and unsigned 8/16/32/64 families|Public static inline C99. Valid cursor, pointers, truthful contiguous buffer length/capacity and live storage. Integer order is big-endian.|Directly usable without a record header. Bytewise I/O supports unaligned byte spans. No arbitrary start bit, width or per-field order. Signed reads such as `quarry_c_read_i16` cast unsigned to signed. Check out-of-range conversion assumptions on the target.|Tst `binary_record_test.cpp` • `WritesAndReadsBigEndianScalars`, `RoundTripsEverySupportedScalarKind`, `RejectsInvalidBoolByte`.|
|2 · H `binary_record.h` lines 174–201, 349 onward and 445–461 · `quarry_c_read_varuint`, `quarry_c_write_varuint`, `quarry_c_copy_bounded`|Public inline. Varuint requires the same unsigned LEB128 convention. Copy needs readable source, adequate destination and non-overlap for nonempty memcpy.|Useful for matching lengths or whole byte copies. A destination capacity check does not establish the source extent or field fit. No sub-byte update.|Tst `binary_record_test.cpp` • `VaruintRoundTripsAndRejectsMalformedInput`, `CopyBoundedCopiesWithinCapacityAndRejectsOverflow`.|
|3 · H `binary_record_v2.h` lines 68–97 · `quarry_c_brf_v2_read_u16`, `quarry_c_brf_v2_write_u32`, `quarry_c_brf_v2_present_bit`|Installed inline helpers. Raw word pointers require the complete two or four bytes in advance. Presence assumes a BRF header and valid bitmap index.|Whole-byte transfer can be composed if checked externally. Presence addressing includes the BRF header and is unsuitable for an arbitrary span.|Tst `binary_record_v2_test.cpp` • `EncodesTheReferenceExampleByteExactly`, `HandlesPresenceAndFieldLookup`, `RejectsMalformedHeadersAndDescriptors`. Record-level evidence only.|
|4 · R `generic_brf.c`, `schema_id.c` and H `generic_brf.h` · `quarry_qbs_parse`, `quarry_qbs_schema_id`, `quarry_brf_validate`, `quarry_brf_get_uint`, `quarry_brf_get_int`, `quarry_brf_get_enum`, `quarry_brf_get_bytes`|Public generic C. Caller supplies matching schema, live backing, workspace, limits and correct root. Private readers include `u16`, `u32`, `u64`.|Reads definitions, enum domains or opaque bytes. Numeric results are values, byte spans borrowed. `quarry_qbs_field_view_t` carries byte offset, bit width and presence index, without a foreign bit-start convention.|Tst `generic_runtime_test.c` and `tests/runtime/generic_runtime_conformance_test.cpp`.|
|5 · R `generic_brf_structures.c`, `generic_brf_varuint.h` · `quarry_brf_validate_with_workspace`, `quarry_brf_array_get_uint`, `quarry_brf_record_array_get`, private `read_varuint`|Public view APIs over validated records. Retain live indices, relations and backing. Internal length reader has no public contract.|Fixed-width resolved elements allow direct indexing. Variable elements may require scans and nested indexing may retain workspace. Array count handling is independent of bit layout.|Tst `generic_varuint_test.cpp` • `CountsAndValues`, `ShortenedPayloadCannotReadRemainingRecordBytes`, `VariableElements`, `RecordArrayCounts`, `MalformedCounts`.|
|6 · R `generic_brf_encoding.c` and H `generic_brf_encoding.h` · `quarry_brf_encode`|Public provider-driven encoding, caller output, limits and workspace.|Can publish layout metadata or results as BRF. Cannot update a foreign field by encoding a new record.|Tst `nested_record_encoding_test.c`, `record_array_encoding_test.c`.|
|7 · `compiler/layout/layout.hpp` • `FieldLocation`, `layout.cpp` lines 408–424, `compiler/qbs/qbs.cpp` lines 451–452 and `compiler/qbs/serializer.cpp` lines 435–436|Compiler internals. Require prepared schema and canonical physical layout.|Offsets refer to the BRF record. QBS preserves metadata. Ordinary fields have bit offset zero and width based on slot size. A variable slot points to a descriptor.|`tests/qbs/qbs_model_test.cpp` includes invalid offset 8. A metadata validation test cannot establish bit extraction.|
|8 · `compiler/backend_c/backend_c.cpp` • `render_decode_ops`, generated `_brf_v2_layout`, `_members`, `_decode_ops` and R `typed_record.c` • `quarry_c_typed_encode`, `quarry_c_typed_decode`, private `scalar_encode`|Generator internals, generated wrappers and public typed runtime. Matched generated headers, epoch, native storage and capacities required.|Compile-time BRF knowledge reduces dispatch work. Typed decode materializes native values. Failed encode may leave partial output. No generated external accessor contract.|Tst `typed_record_test.cpp`, `tests/backend_c/backend_c_test.cpp`, [#77](https://github.com/ip332/quarry/pull/77) and [#79](https://github.com/ip332/quarry/pull/79).|
|9 · H `typed_record.h` • `QUARRY_C_PACKED_PRESENCE`, generated `quarry_presence_bits` and `--c-optimize-size`|Generated native storage policy. Consumers exchanging native objects must agree on storage.|Packs presence flags for scalar, enum and nested fields. Lengths or counts govern variable data. No packing of arbitrary scalar values. Wire bytes unchanged.|Tst `typed_record_test.cpp` • `PackedPresenceCrossesByteBoundaryAndPreservesScalarZero`, [#121](https://github.com/ip332/quarry/pull/121).|

**An important composition limit.** At Q, `quarry_c_write_u16` issues two successive byte writes. With one available byte, the high byte can be written and the cursor advanced before the second write reports capacity failure. A corresponding short read may consume a prefix. This follows from the source, not a test run. It is compatible with staged cursor I/O. An external all-or-unchanged update requires validating the whole operation before publication. Do not change established cursor behavior or infer hardware atomicity.

**Historical versus current.** [PR #38](https://github.com/ip332/quarry/pull/38) merged a [feasibility study](https://github.com/ip332/quarry/blob/38ec710250e2bbcd4834749794c657684d14fb9a/docs/specifications/bitfield-feasibility.md), not a feature. Baseline `21976b6861b91a87acbbe5ba8da5d5be265ef090`, sketch `e342dfc5ed65a7034faa51b4f3f4bd0f78413283`, merge `7420b1ca663efa28bb27876fd76ef2474f5601f6`. The paper proposed explicit packed groups, one group presence decision and a uniform LSB-first convention. It illustrated spanning members and future generated operations. No implemented generalized engine or performance evidence was identified there.

[BRF v2](https://github.com/ip332/quarry/blob/38ec710250e2bbcd4834749794c657684d14fb9a/docs/specifications/binary-record-format.md#L815-L851) packs slots without implicit ABI padding. [QBS REQ-QBS-006](https://github.com/ip332/quarry/blob/38ec710250e2bbcd4834749794c657684d14fb9a/docs/specifications/quarry-binary-schema.md#L116-L117) and its bit-precision provision reserve metadata, not spanning semantics. `include/quarry/runtime/binary_record_v2.hpp` lines 321, 467 and 610 enforce byte alignment on relevant C++ paths. BRD 0.1 `schema-language.md` REQ-SL-037–042 permits bounded variable counts, distinct from fixed-width elements. No foreign format needs to fit those rules. Treat external positions as data when needed. Leave compiler layout, identity and serialization intact.

**Experimental boundary.** #142 concerns immutable generic BRF schema metadata. Its paused work is excluded from the capability baseline. It would not supply the missing external operation. No private helper, unmerged feature or proposed syntax is counted as supported.

## 5. Requirements-to-capability matrix

Numbers refer to §4. “Composition” includes explicitly identified caller work. It does not imply that Quarry alone supplies an operation.

|Requirement|S · snapshot|T · telemetry|Current coverage and remaining work|
|---|---|---|---|
|Stable bytes and length|Two-byte register copy|Window with validated extent|1–3 support caller storage. Caller must establish readable extent, writability and lifetime before handing over memory.|
|Whole scalars|Read big-endian word|Only aligned matching channels|1 or 3 sufficient for matching unsigned words. No general mixed-order selector.|
|Location and bit significance|Ten bits inside a known word|Eleven bits from an arbitrary stream position|7 describes BRF only. Application must resolve the external convention. A checked common operation may be worthwhile.|
|Numeric interpretation|Ten-bit signed, including negative extrema|Unsigned, up to full native supported width|1 handles standard widths only. Need independent width-specific arithmetic and documented signed portability.|
|Preserving updates|Adjust shadow, leave flags intact|Correct channel, retain adjacent samples|1 can write a precomputed whole word after complete preflight. 2 can copy a prepared span. Neither checks subfield ownership or supplies an unchanged-on-failure contract.|
|Runtime metadata|No requirement|Directory owned by caller|4–7 optionally carry values. Application validates references, overlap and selection. No new public interface required to store them.|
|Compile-time knowledge|Known masks and positions|Only supported range and conventions known|8 specializes BRF. External constant geometry can be handled by ordinary application compilation. No new generator justified.|
|Presence and meaning|Instrument decides usability|Collector decides missing codes|9 can publish a scalar’s presence once decided. No generic reason policy needed.|
|Deployment|No reader or directory required|Bounded working set even with changing layout|1–3 are inline candidates. Independent linkage and exact RAM use require §7 checks. 4–9 would introduce unnecessary work if included solely for extraction.|

**Answer on composition.** Without changing Quarry or adding any public interface, both applications can complete their tasks using their own arithmetic, existing byte operations where useful and optional ordinary record I/O. There is no identified supported composition of *only* existing Quarry operations that supplies the complete checked foreign-field contract. A comparison must count the application glue, including any validation or staging. Otherwise it credits Quarry for work done elsewhere.

## 6. Architectural alternatives and trade-offs

Letters in this report apply to Quarry #145. In particular, Quarry B corresponds most closely to **VSF #8 alternative C**.

|Alternative|Reuse and duplication|Portability, build and deployment|Specialization, compatibility and maintenance|
|---|---|---|---|
|A · Existing Quarry composition|Good for industrial count and S word access. T still needs caller processing. Reuse matching scalar logic, duplicate residual checks in consumers.|Public C99 headers plus configured version header for byte helpers. Optional records need corresponding runtime. No external schema requirement.|Constant positions can optimize in application code. Preserve existing behavior. Document the limits of legacy helpers and pin supported versions. Consumers own combination tests.|
|B · Small independently deployable primitives|Shared bounds, integer interpretation and selective updates could benefit S and T. Avoid parallel whole-record or whole-scalar codecs. Value depends on how much caller work really disappears.|Plausible in portable C without schema or generator. Additional source or package surface and compiler support checks. No established link proof.|Compare constant and dynamic inputs. Additive compatibility only if existing callers and headers remain unaffected. Long-term support for failure semantics, documentation, compiler matrix and conformance becomes Quarry’s responsibility.|
|C · Schema-described external interpretation|Potentially useful across many changing directories. Duplicates application directory semantics and may repeat QBS-like lookup. No independent need for a common external schema shown.|May require host preparation, validation and runtime metadata access. Could stay separate from BRF, but a schema reader would defeat the smallest deployment if mandatory.|Prevalidation may amortize costs. Highest evolution, diagnostics, versioning and compatibility burden. A new grammar would require separate justification.|
|D · Specialize known external layouts|Good fit for S. Repeats logic across many layouts and cannot cover T’s variable positions by itself.|Simple constants may need only C. A generator would introduce a host tool, reproducible artifact and rebuild obligations. Avoid assuming target-side tools.|Compiler folding is possible without new Quarry generation. Generated variants risk code growth, stale layouts and new version checks. Require measured value before adding a generator.|
|E · Entirely application-owned processing|No Quarry dependency for the external step. Best if requirements diverge or helpers are trivial. Repeats validation and portability work across products.|Applications choose their supported C targets and tools. Existing Quarry use elsewhere is optional. No release coupling for the operation.|Allows exact domain specialization. No new Quarry API or epoch burden. Each application maintains its own checks and evidence.|

### Resource comparison by alternative — analytical only

|Alternative|Linked code and immutable data|Retained RAM, caller workspace, stack and heap|Potential execution cost|
|---|---|---|---|
|A|Inline operations plus glue. Count any optional record code and descriptors separately.|Cursor state plus caller temporaries. Optional QBS indexes may persist. Stack depends on inlining. No heap needed by scalar helpers.|Repeated byte checks or duplicated preflight. Whole-word cases may be cheap.|
|B|Shared text versus repeated inline code. No required record tables in the hypothesis.|Aim for no retained mutable state or mandatory heap. Count local width arithmetic, any staging, call depth and compiler helpers.|Bounds and order decisions, possible calls and wide arithmetic on narrow targets.|
|C|Interpreter, admission logic and possibly per-field constants.|Live metadata and any index/cache, temporary validation state and traversal stack. Caller storage could avoid heap but still scales.|Setup, lookup, dispatch and extraction. Report cold and repeated costs separately.|
|D|Per-layout code or constants. May fold location calculations or expand text per site.|Potentially no retained metadata for fixed inputs. Count locals, spills and optional fallback. No inherent heap need.|May eliminate dynamic work. Larger instruction footprint can offset savings.|
|E|Application code only for this operation. Count duplicate copies in multi-module builds.|Application-defined retained state, locals, scratch and stack. Use the same no-heap comparison profile.|Baseline for actual work. Same checks must be present even when location is constant.|

A and E differ in the use of Quarry byte utilities. D is an optimization dimension that can accompany A, B or E. Do not compare a specialized unchecked read with a general checked update. A linkable implementation in C would still need a supported distribution and maintenance policy.

## 7. Embedded deployment and dependency analysis

**Verified organization at Q.**

- Root `CMakeLists.txt` declares C++ and C, selects strict C99, configures `quarry/runtime_c/version.h`, installs runtime headers and archive, and includes compiler, tools and tests. `compiler/CMakeLists.txt` locates Protobuf and Abseil. A full source configuration is not evidence of a self-contained C consumer build.
- `runtime_c/CMakeLists.txt` defines static `quarry_runtime_c` exported as `Quarry::runtime_c` with C99 usage requirements. Typed records, schema identity, generic read, API, structures, encoding, traversal and printing are separate source files in one archive. There is no dedicated external-processing component in that list.
- `binary_record.h` uses standard C headers and includes `quarry/runtime_c/version.h`. `binary_record_v2.h` includes the former. The version header is configured SDK metadata, distinct from generated user records. A preinstalled SDK may suffice for a scalar-only translation unit. Copying an isolated checkout header without its configured include tree is not a supported independence demonstration.
- `cortex_m/CMakeLists.txt` and `cortex_m/README.md` describe a separate smoke build linking a typed-codec archive and generated workload. The documented comparison checks sections and machine-code differences. It provides a measurement precedent, not an external-operation binary or hardware timing result.

**Feasibility inference.** Ordinary byte operations need no intrinsic BRF framing, QBS parser, schema-generated types, Python, C++ runtime, Linux service or dynamic allocation. Existing source separation makes independent delivery plausible. A static archive does not guarantee exclusion of unrelated routines. Object grouping, references, toolchain support, compiler-generated arithmetic calls, inlining, section collection and link-time optimization all matter. No ELF, map or object from a #145 implementation exists in this review.

### Evidence required before claiming independent deployment

|Question|Future check and required evidence|
|---|---|
|Can a consumer build offline?|Use a clean, disconnected C-only consumer with the declared distributable inputs, C compiler and linker. Record include closure, compiler driver, complete commands, SDK preparation and generated inputs. Identify build-host dependencies separately. Test without Python, C++, Linux services, model compiler or user-generated definitions in the consumer environment.|
|What actually links?|Retain final executable, archive-member selection, map, sections, symbols, relocations and unresolved/imported references. Compare a live scalar-only path and a live candidate with a harness-only control. Check the reachable call graph and disassembly where symbols were inlined or stripped.|
|What must stay absent?|Check for BRF validation or serialization, QBS parsing, generated records, reflection, printing, unrelated runtime objects, OS services, C++ runtime and allocation. Distinguish harmless declarations from actual linked code. Record required C library and compiler support including 64-bit helpers.|
|Does removal depend on flags?|Compare ordinary linkage with and without section garbage collection and LTO where supported. Record per-configuration results. Inspect startup copy tables and relocations to distinguish true ROM from writable copies. Never generalize an optimized result to all builds.|
|How is memory bounded?|Count static objects, peak live caller storage, initialization and steady-state scratch, nested calls and stack high-water. Inspect allocation references and observe heap calls in supported runs. Exercise separate contexts and repeated failures. No hidden scratch or mandatory allocator in the intended profile.|

A failed independence check disqualifies that deployment claim. An unavailable target is unverified. Neither outcome is repaired by a claim that a linker should remove code.

## 8. Estimated resource implications

**Analytical quantities, not performance predictions.**

- For a contiguous run of *w* bits beginning *r* positions into a byte in the declared traversal order, the touched span is ⌈(r + w) / 8⌉ bytes. S uses two bytes and T’s illustrated field uses two. An aligned 64-bit value needs eight. With seven preceding bits it needs nine. This describes ordinary contiguous byte traversal only. A nine-byte span does not imply a 72-bit result.
- A full shadow of that touched span would cost up to nine bytes for such runs through width 64, excluding all other state. This is one possible accounting bound, neither required scratch nor a stack guarantee. Full-span prevalidation may avoid staging in some applications. Concurrent access and device side effects remain outside the guarantee.
- At Q, a legacy cursor contains a pointer and two `size_t` members. With equal four-byte sizes and natural layout, a materialized cursor would occupy 12 bytes. With equal eight-byte sizes it would occupy 24. Check ABI padding and optimization. A cursor is neither mandatory retained RAM nor a measured stack frame.
- For *N* live entries of *d* bytes, a resident table costs *N × d* before headers, alignment, indexes or startup copies. At 64 and 1,024 entries, each extra byte per entry adds 64 and 1,024 bytes respectively. This is a sensitivity calculation, not a proposed descriptor. Borrowing an existing table may add no copy but retains its lifetime.
- Code bytes, actual stack, heap calls, setup time and cycles cannot be inferred credibly from source size. A zero-allocation design objective does not imply zero caller memory. There is no defensible numeric ranking of B versus A, D or E yet.

**Historical control only.** [Quarry #66](https://github.com/ip332/quarry/pull/66) reported an 881-byte QBS, a 252-byte BRF and equal generated/generic checksums of 711237 for its own workload. [#79](https://github.com/ip332/quarry/pull/79) reported a 21–40% typed decode improvement on Raspberry Pi 3 after generated decode operations and an API epoch change. Neither measures arbitrary external fields or predicts savings here. Do not charge those schema bytes to a scalar-only operation.

## 9. Proposed verification and measurement methodology

### Independent correctness before comparisons

Freeze each fictional example’s byte sequence, available length, start convention, direction, first bit significance, width, signed interpretation, requested update and expected complete output before seeing implementation results. Distinguish byte order across a word from the order of bits traversed within each byte. An order label alone is insufficient. Interpret an unsigned pattern before any signed interpretation. A domain owner can inspect a pattern before conversion.

Derive expected values by positional arithmetic and check independently by grouping bits or reconstructing the exact bytes. Independent AI-assisted review followed by human owner approval is acceptable. Record origin and review of future synthetic material. Use no upstream fixtures, device definitions or restricted derivatives. These examples define questions for verification, not a public error enumeration or ABI.

|Case|Independent expectation|What it distinguishes|
|---|---|---|
|S read and replace|B6 D3 → 877 → −147. With −2 the shadow is BF E3. The original stays B6 D3.|Raw versus signed, independent flags and writable versus read-only storage.|
|T read and replace|D3 6A 90 → 1242. Replacing with zero gives C0 02 90. With only D3 6A accessible the read must still succeed.|Runtime start and width, prefix, suffix and absence of an extra-byte requirement.|
|Deliberate layout mismatch|Move T’s start one bit later but keep the original expectation. Last four bits of D3 give 3 and first seven of 6A give 53. Result 3 × 128 + 53 = 437. Report a failed conformance comparison against 1242.|The negative control passes only when that specific mismatch is detected. Never rewrite the expected result from a comparator.|
|Endian and alignment|12 34 gives 4660 in big-endian and 13330 in little-endian. Repeat at an odd address with guards.|Avoid native-word alignment and host-endian assumptions.|
|One bit and zero|A set bit is unsigned 1 or signed −1. A clear bit is 0. Replacing the low bit of A4 with 1 yields A5.|Width-one sign, valid zero, preservation of seven neighbors.|
|Signed and unsigned limits|Ten-bit signed range −512 through 511. For 64 bits, all ones means unsigned 18446744073709551615 or signed −1. Only the top bit set means signed −9223372036854775808. Top bit clear and all lower bits set gives 9223372036854775807.|No floating intermediary, silent narrowing or shifts by a full type width.|
|Unaligned full width|MSB-first, skip seven bits in a byte 01, followed by seven 00 bytes and a final 01. The selected 64 bits have only their first bit set. The final low bit lies outside the selection. Eight available bytes are short.|Nine-byte extent, neighbor preservation and exact boundary.|
|Errors and state|Reject widths 0 and above 64 in the comparison profile, unsupported ordering, unrepresentable extents, short spans, S +512 or −513 and T 2048. Retain the entire destination, including guards. Report failure separately from valid zero and never publish a stale result.|Distinguish invalid layout, insufficient span, numeric fit and unsupported capability. Check the agreed cursor/result behavior separately.|
|Context independence|Interleave independent input and output contexts, then repeat after errors with distinct guard bytes. Verify any declared scratch limit and exhaustion behavior.|Caller ownership, deterministic repeated operation and reentrancy. No assumption of concurrent access to shared writable bytes.|

**Portable baseline.** Verify strict C99 where claimed by Quarry and a C11 consumer where applicable. State eight-bit byte and exact-width integer prerequisites, including available 64-bit arithmetic. Document behavior where a prerequisite is absent. Check integer promotions, signed conversions, size and offset bounds before access, negative extrema, aliasing, overlap policy and alignment. Avoid native bit-field layout assumptions. Exercise GCC and Clang, debug and optimized builds, address and undefined-behavior instrumentation where supported, 32- and 64-bit environments and both endian classes where available. Record unsupported configurations rather than inferring them from a host run.

### Matched comparisons proposed for later authorization

1. **Freeze equivalent work.** Use a harness-only control, A with all required glue, B only if separately authorized, E as an independent application comparator and D for genuinely fixed layouts. Include C only after a distinct need is accepted. Report unsupported cells. A raw helper without required checks is a partial control, never a full pass.
2. **Separate workloads.** Run matching whole words, S and T independently. Separate read, successful update and rejected update. Compare constant versus runtime geometry without allowing specialization to see information unavailable to peers. Distinguish initialization, directory admission, lookup, payload operation and optional record integration. Never hide setup or charge a BRF reader to only one candidate in the primitive comparison.
3. **Control compilation.** Use the same toolchain, ABI, optimization, link script, libraries, processor mode and inputs within each pair. Preserve an observable result and check it independently to prevent dead work. Report harness and full images plus differences. Check nonlinear effects such as pulled-in support routines and shared code. Repeat in a clean build directory.
4. **Coordinate with V #10.** For scale comparisons use original 8 × 8 and 128 × 8 operation sets (64 and 1,024 entries), stripped and named metadata only where meaningful. Use at least five runs and 10,000 shuffled requests per run with recorded seeds and identical order. Smaller fixed cases remain separate. Consider a host control and at least two candidate MCU environments under the separate platform review. Cortex-M, ESP32 and embedded Linux are candidate classes only.
5. **Measure elapsed work.** Separate cold start and steady state. Record clock source, resolution, counter wrap, timing overhead, interrupts, cache state, memory placement, flash waits and compiler flags. Report per-operation median, p99, worst observed cycles or time and variation across runs. A cross-build supplies no execution latency. No board, budget or qualification is selected.
6. **Retain evidence.** Pin source, generated inputs where relevant, toolchain, target, flags, dependencies, layout manifest, expected answers and checksums. Keep full commands, maps, ELF and section reports, stack and allocation records, measurements and raw verdicts under the applicable rights policy. Separate semantic agreement from byte-identical build claims.

|Measurement|Required comparison evidence|
|---|---|
|Linked code and immutable data|Final executable text, literals, tables, descriptors and support routines, alignment, shared versus incremental cost, flash load image of initialized data. Archive size alone is insufficient.|
|Retained RAM and workspace|Writable globals, initialized and zeroed data, live contexts, retained views/indexes and caller buffers. Show input/output separately. Report initialization and operation scratch peaks and overlapping lifetimes without double counting.|
|Stack and heap|Static stack reports with call paths plus observed high-water under matched runs. Count allocation calls, peak live bytes and failures. Report measurement coverage and runtime support functions.|
|Dependencies and compatibility|Consumer-only build log, source/build dependency inventory, final link inspection from §7, existing typed/generic regression results and unchanged wire bytes and generated identities for unaffected inputs.|
|Latency and correctness|Inputs and counts per path, expected and actual results including guards, raw samples, timing controls and rejected cases. Report the first difference before interpreting performance.|

**Result policy.** Conformance failures block the affected capability. Unexpected comparator differences require triage even if both appear plausible. Known divergences require pinned scope, independent expected answer, explanation, owner review and retest trigger. An unavailable optional comparator is skipped with reason. An absent required configuration blocks its claim. Unimplemented cases are deferred. No skip is a conformance pass. No future gate is activated by this assessment.

## 10. Recommended disposition

**Stage B is authorized for architecture and interface proposals only.** Use A immediately where the published contract already matches. Keep E as the no-change baseline. The concrete repeated gap is checked subfield handling across arbitrary positions and widths, including selective updates. It is independent of both instruments and telemetry semantics. No evidence yet shows that distributing this work through Quarry is cheaper to maintain than application ownership.

- **Reject A as a complete existing solution** to both examples. Accept it for matching whole words and as a composition baseline.
- **Defer C.** Neither application needs a shared definition language, model traversal or record format change. Reopen only with evidence of multiple consumers needing the same runtime description and validation semantics beyond arithmetic.
- **Retain D as a conditional optimization.** Ordinary compilation may suffice for S. Reject a new standalone generator as a prerequisite and reject fixed-only processing for T.
- **Prefer E if evidence is weak.** Stop if real users do not confirm the overlap, if existing composition is comparably clear and safe, if independent delivery cannot be demonstrated, or if expected support cost outweighs a measurable or maintainability benefit. No change is a valid successful outcome.

### Separately gated stages

|Stage|Only after explicit owner approval|Review evidence and stop condition|
|---|---|---|
|B · Detailed architecture and interface proposal (authorized)|Confirm independent user needs, compare existing compositions, document boundaries, compatibility, failure semantics, portability assumptions and deployment alternatives. No implementation.|Review whether a small capability removes meaningful duplicated obligations. Stop if the common portion is trivial, application-specific or requires unjustified coupling.|
|C · Isolated feasibility experiment|Only after approval of B. Compare a minimal candidate against A and E with original examples. Include D where justified. Keep production code and formats unchanged.|Require independent conformance, unchanged failed destinations, reproducible C-only build and preliminary dependency proof. Stop or revise on disagreement.|
|D · Comparative embedded measurements|Only after review of C. Apply §§7–9 under separately approved platform conditions.|Require matched evidence and an explicit account of missing results. Compare maintenance and resource costs with no change. No qualification by inference.|
|E · Production implementation|Only after a separate affirmative decision based on D and an approved scope.|Require compatibility review, packaging, documentation, supported versions, release and maintenance ownership, existing regressions and independent conformance. No automatic progression.|

## 11. Implications for VSF

- **#8.** Stage A remains approved. Its preferred C corresponds to Quarry B. Its fallback A corresponds to application ownership here, possibly with existing byte helpers. Stage B remains separately gated. It can define observable requirements, ownership and domain policies without waiting for #145. Final selection should consider the investigation and any later proven capability. This report supplies no production provider.
- **#4 and Quarry #142.** Compiled definition storage and access remain independent. A supported model reader can provide location values to any provider. Keep reader costs and replacement checks separate from external operations. #142’s static-descriptor work is neither resumed nor a prerequisite for this assessment.
- **#7.** Keep the offline, independent C11 control free of Quarry, Python, C++ and Linux services. Run any Quarry-enabled candidate in a separate comparison profile against the same hand-derived results. The control does not mandate a second production implementation.
- **#10.** Coordinate accounting, scale and timing controls without inheriting model-specific provisional budgets or selecting hardware.
- **Project boundaries.** VSF owns signal semantics, protocol policy and final publication choices. Observation serialization is optional and separate. Quarry receives no application models or protocol logic. Respect [VSF #6](https://github.com/AutomotiveSystemsConsulting/VehicleSignalsFramework/issues/6) provenance and quarantine. No source transfer, data clearance or dependency adoption follows from this review.

## 12. Mapping to every Quarry #145 acceptance criterion

|Issue criterion|Assessment evidence|What remains unverified|
|---|---|---|
|1. Map use cases to symbols, preconditions, tests and gaps with independent expectations.|§§3–5 and §9. S and T, aligned control, IDs 1–9, worked values and negative cases.|No field implementation or execution. Fictional examples establish plausibility only.|
|2. Assess portable C, alignment, byte order, integer assumptions, tools and independent linkage.|§§4, 7 and 9. C99/header prerequisites, signed casts, cursor limits, SDK versus consumer, archive and final-image checks.|No standalone candidate linked or qualified. The issue allows specification of how to verify independence.|
|3. Compare code, constants, RAM, scratch, stack, allocation and execution, separating estimates and evidence.|§§6–9. Five alternatives, analytical bounds, historical controls, matched workload and proposed measurements.|Numerical comparisons require separately authorized C and D stages. No benchmark was run.|
|4. Evaluate compatibility with callers, generated bindings, releases, wire formats and ongoing maintenance.|§§4, 6, 7 and 10. Preserve cursor behavior, public contracts, generated epochs, BRF/QBS bytes and existing runtime separation.|Any future proposal needs release-specific compatibility and regression evidence.|
|5. Recommend disposition with trade-offs and owner review before design or implementation.|§§10–13. Conditional B investigation, A reuse, E exit, C deferred, D optional.|Stage A approved. Stage B proposal only. Stages C–E remain gated.|

## 13. Owner decisions

The owner approved Stage A after independent review. These decisions govern the alternatives and future measurement plans above.

1. Prefer alternative B for further investigation as a small, independently deployable generic capability. No provider has been selected.
2. Reuse existing Quarry utilities wherever their documented contracts suffice.
3. Retain application-owned processing as a valid fallback.
4. Defer a complete external-layout interpreter, a new schema language and a new code-generation backend.
5. Preserve BRF and QBS formats and existing serialization behavior.
6. Keep Quarry general-purpose. Automotive semantics and protocol processing belong outside Quarry.
7. Require evidence of independent portable C deployment before claiming support.
8. Preserve compatibility with Quarry’s strict C99 requirements and the portable C11 environment used by VSF.
9. Consider reads and checked updates in the architecture. Prioritize reads in any separately authorized initial experiment. No implementation is authorized.
10. Preserve existing cursor and BRF encoder behavior, including their current failure contracts.
11. Minimize new public API surface, dependencies, packaging changes and ongoing maintenance.
12. Keep [#142](https://github.com/ip332/quarry/issues/142) and [#145](https://github.com/ip332/quarry/issues/145) independent. The former’s Stage B remains paused.

**Review boundary.** Stage B may propose responsibilities, deployment options and interface contracts. Each of Stages C, D and E requires separate owner authorization. This record neither establishes a public API nor authorizes an experiment.

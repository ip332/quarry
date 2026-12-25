#include "quarry/runtime_c/generic_brf.h"

#include <gtest/gtest.h>

#include <cstdint>
#include <vector>

namespace {
using Bytes = std::vector<uint8_t>;

// A BRF v2 record with a single present variable field at offset 25.
Bytes record(uint8_t id, const Bytes& payload) {
    Bytes bytes{2, 0, 0, 16, 0, 0, 0, id, 0, 0, 0, 9};
    auto append32 = [&](size_t n) {
        for (int shift : {24, 16, 8, 0})
            bytes.push_back(static_cast<uint8_t>(n >> shift));
    };
    append32(25 + payload.size());
    bytes.push_back(1);
    append32(25);
    append32(payload.size());
    bytes.insert(bytes.end(), payload.begin(), payload.end());
    return bytes;
}

class GenericVaruint : public testing::Test {
protected:
    // Root array of u16 by default. Nested tests use a child with one bytes field.
    quarry_qbs_record_view_t records[2]{{1, 0, 1, 1, 1, 9, 0, 0, 0}, {2, 1, 1, 1, 1, 9, 0, 0, 0}};
    quarry_qbs_field_view_t fields[2]{{0, 0, 17, 64, 0, 8, 2, 0, 0}, {0, 2, 17, 64, 0, 8, 2, 0, 0}};
    quarry_qbs_type_view_t types[3]{
        {16, 0, 0, 1, 1024, 0}, {5, 1, 2, 0, 0, 0}, {14, 0, 0, 0, 0, 256}};
    quarry_qbs_view_t schema{};
    quarry_workspace_t workspace{};
    static constexpr size_t capacity = 1025;
    quarry_brf_record_node_t nodes[capacity]{};
    quarry_brf_field_state_t states[capacity]{};
    quarry_brf_validation_frame_t frames[capacity]{};
    quarry_brf_record_array_relation_t relation{};
    uint32_t maps[capacity]{}, elements[capacity]{};
    quarry_brf_record_view_t view{};
    quarry_brf_array_view_t array{};
    Bytes bytes;

    void SetUp() override {
        schema.records = records;
        schema.record_count = 2;
        schema.fields = fields;
        schema.field_count = 2;
        schema.types = types;
        schema.type_count = 3;
        workspace.nodes = nodes;
        workspace.field_states = states;
        workspace.field_maps = maps;
        workspace.frames = frames;
        workspace.node_capacity = workspace.field_state_capacity = capacity;
        workspace.field_map_capacity = workspace.frame_capacity = capacity;
        workspace.arrays = &relation;
        workspace.array_elements = elements;
        workspace.array_capacity = 1;
        workspace.array_element_capacity = capacity;
    }

    quarry_generic_status_t validate(const Bytes& payload, bool graph) {
        bytes = record(1, payload);
        if (graph)
            return quarry_brf_validate_with_workspace(&schema, records, bytes.data(), bytes.size(),
                                                      &view, &workspace, nullptr);
        return quarry_brf_validate(&schema, records, bytes.data(), bytes.size(), &view, nullptr);
    }
};

struct CountCase {
    unsigned count;
    Bytes prefix;
};
const CountCase cases[] = {{1, {1}},         {127, {127}},     {128, {0x80, 1}}, {129, {0x81, 1}},
                           {130, {0x82, 1}}, {255, {0xff, 1}}, {256, {0x80, 2}}, {1024, {0x80, 8}}};

TEST_F(GenericVaruint, CountsAndValues) {
    for (const auto& [count, prefix] : cases) {
        SCOPED_TRACE(count);
        Bytes payload = prefix;
        for (unsigned i = 1; i <= count; ++i) {
            payload.push_back(static_cast<uint8_t>(i >> 8));
            payload.push_back(static_cast<uint8_t>(i));
        }
        for (bool graph : {false, true}) {
            SCOPED_TRACE(graph);
            const auto status = validate(payload, graph);
            EXPECT_EQ(status, QUARRY_GENERIC_OK);
            if (status != QUARRY_GENERIC_OK)
                continue;
            const auto get = quarry_brf_get_array(&view, 0, &array);
            EXPECT_EQ(get, QUARRY_GENERIC_OK);
            if (get != QUARRY_GENERIC_OK)
                continue;
            EXPECT_EQ(array.count, count);
            uint64_t value = 0;
            EXPECT_EQ(quarry_brf_array_get_uint(&view, &array, count, &value),
                      QUARRY_GENERIC_INVALID_ARGUMENT);
            for (unsigned i = 0; i < count; ++i) {
                const auto read = quarry_brf_array_get_uint(&view, &array, i, &value);
                EXPECT_EQ(read, QUARRY_GENERIC_OK);
                if (read != QUARRY_GENERIC_OK)
                    break;
                EXPECT_EQ(value, i + 1);
            }
        }
    }
}

TEST_F(GenericVaruint, ShortenedPayloadCannotReadRemainingRecordBytes) {
    ASSERT_EQ(validate({2, 0, 1, 'A', 'B'}, false), QUARRY_GENERIC_OK);
    ASSERT_EQ(quarry_brf_get_array(&view, 0, &array), QUARRY_GENERIC_OK);
    array.payload_size = 3;
    uint64_t value = 0;
    EXPECT_EQ(quarry_brf_array_get_uint(&view, &array, 1, &value), QUARRY_GENERIC_MALFORMED_BRF);
}

TEST_F(GenericVaruint, VariableElements) {
    Bytes payload{2, 0x80, 1};
    payload.insert(payload.end(), 128, 'a');
    payload.insert(payload.end(), {1, 'b'});
    for (bool graph : {false, true}) {
        types[1] = {13, 0, 0, 0, 0, 128};
        ASSERT_EQ(validate(payload, graph), QUARRY_GENERIC_OK);
        ASSERT_EQ(quarry_brf_get_array(&view, 0, &array), QUARRY_GENERIC_OK);
        quarry_string_view_t text{};
        ASSERT_EQ(quarry_brf_array_get_string(&view, &array, 0, &text), QUARRY_GENERIC_OK);
        EXPECT_EQ(text.size, 128U);
        types[1].code = 14;
        ASSERT_EQ(validate(payload, graph), QUARRY_GENERIC_OK);
        ASSERT_EQ(quarry_brf_get_array(&view, 0, &array), QUARRY_GENERIC_OK);
        quarry_bytes_view_t blob{};
        ASSERT_EQ(quarry_brf_array_get_bytes(&view, &array, 1, &blob), QUARRY_GENERIC_OK);
        ASSERT_EQ(blob.size, 1U);
        EXPECT_EQ(blob.data[0], 'b');
        --array.payload_size;
        EXPECT_EQ(quarry_brf_array_get_bytes(&view, &array, 1, &blob),
                  QUARRY_GENERIC_MALFORMED_BRF);
        EXPECT_EQ(validate({1, 0x80}, graph), QUARRY_GENERIC_MALFORMED_BRF);
    }
}

TEST_F(GenericVaruint, RecordArrayCounts) {
    types[1] = {15, 0, 0, 1, 0, 0};
    const auto child = record(2, {'x'});
    for (const auto& [count, prefix] : cases) {
        SCOPED_TRACE(count);
        Bytes payload = prefix;
        for (unsigned i = 0; i < count; ++i) {
            payload.push_back(static_cast<uint8_t>(child.size()));
            payload.insert(payload.end(), child.begin(), child.end());
        }
        ASSERT_EQ(validate(payload, true), QUARRY_GENERIC_OK);
        ASSERT_EQ(quarry_brf_get_record_array(&view, 0, &array), QUARRY_GENERIC_OK);
        EXPECT_EQ(array.count, count);
        quarry_brf_record_view_t nested{};
        ASSERT_EQ(quarry_brf_record_array_get(&view, &array, count - 1, &nested),
                  QUARRY_GENERIC_OK);
        EXPECT_EQ(nested.bytes, bytes.data() + bytes.size() - child.size());
        EXPECT_EQ(quarry_brf_record_array_get(&view, &array, count, &nested),
                  QUARRY_GENERIC_INVALID_ARGUMENT);
    }
}

TEST_F(GenericVaruint, VariableRecordLengths) {
    types[1] = {15, 0, 0, 1, 0, 0};
    for (unsigned length : {127U, 128U, 129U, 130U}) {
        SCOPED_TRACE(length);
        const auto child = record(2, Bytes(length - 25, 'x'));
        Bytes payload{1, static_cast<uint8_t>(length)};
        if (length >= 128)
            payload.push_back(1);
        payload.insert(payload.end(), child.begin(), child.end());
        ASSERT_EQ(validate(payload, true), QUARRY_GENERIC_OK);
        ASSERT_EQ(quarry_brf_get_record_array(&view, 0, &array), QUARRY_GENERIC_OK);
        quarry_brf_record_view_t nested{};
        ASSERT_EQ(quarry_brf_record_array_get(&view, &array, 0, &nested), QUARRY_GENERIC_OK);
        EXPECT_EQ(nested.size, length);
        --array.payload_size;
        EXPECT_EQ(quarry_brf_record_array_get(&view, &array, 0, &nested),
                  QUARRY_GENERIC_MALFORMED_BRF);
        payload.pop_back();
        EXPECT_EQ(validate(payload, true), QUARRY_GENERIC_MALFORMED_BRF);
    }
}

TEST_F(GenericVaruint, MalformedCounts) {
    Bytes overflow(9, 0x80);
    overflow.insert(overflow.end(), {2, 0, 1, 0, 2});
    for (bool graph : {false, true}) {
        EXPECT_EQ(validate({0}, graph), QUARRY_GENERIC_OK);
        for (const auto& bad : {Bytes{}, Bytes{0x80}, Bytes(10, 0x80), Bytes{0x80, 0},
                                Bytes{0x80, 1, 0, 1}, overflow})
            EXPECT_EQ(validate(bad, graph), QUARRY_GENERIC_MALFORMED_BRF);
    }
}
} // namespace

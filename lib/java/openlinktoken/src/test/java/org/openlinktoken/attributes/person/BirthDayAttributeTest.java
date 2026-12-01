/* SPDX-License-Identifier: MIT */
package org.openlinktoken.attributes.person;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.ObjectInputStream;
import java.io.ObjectOutputStream;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class BirthDayAttributeTest {

    // Same inputs and expectations as birth_day_attribute_test.py, to keep Java and Python in parity.
    private static final Map<String, String> VALID_VALUES = Map.ofEntries(
            Map.entry("1", "01"),
            Map.entry("01", "01"),
            Map.entry("9", "09"),
            Map.entry("10", "10"),
            Map.entry("19", "19"),
            Map.entry("20", "20"),
            Map.entry("29", "29"),
            Map.entry("30", "30"),
            Map.entry("31", "31"),
            Map.entry("  1  ", "01"),
            Map.entry("\t31\n", "31"));

    private static final String[] INVALID_VALUES = {
            "0", "00", "32", "99", "-1", "+1", "001", "031", "1.5", "1e0", "abc", "1 2", "",
            " ", "\uFF11\uFF12", "1\u00A0" };

    private BirthDayAttribute birthDayAttribute;

    @BeforeEach
    void setUp() {
        birthDayAttribute = new BirthDayAttribute();
    }

    @Test
    void getName_ShouldReturnBirthDay() {
        assertEquals("BirthDay", birthDayAttribute.getName());
    }

    @Test
    void getAliases_ShouldReturnBirthDayAndDayOfBirthAliases() {
        assertArrayEquals(new String[] { "BirthDay", "DayOfBirth" }, birthDayAttribute.getAliases());
    }

    @Test
    void validateAndNormalize_ValidDay_ShouldAcceptAndPadToTwoDigits() {
        VALID_VALUES.forEach((input, expected) -> {
            assertTrue(birthDayAttribute.validate(input), "Should be valid: [" + input + "]");
            assertEquals(expected, birthDayAttribute.normalize(input), "Normalized value for: [" + input + "]");
        });
    }

    @Test
    void validateAndNormalize_InvalidDay_ShouldRejectWithoutCoercion() {
        for (String input : INVALID_VALUES) {
            assertFalse(birthDayAttribute.validate(input), "Should be invalid: [" + input + "]");
            assertThrows(IllegalArgumentException.class, () -> birthDayAttribute.normalize(input),
                    "Normalize should reject: [" + input + "]");
        }
    }

    @Test
    void validateAndNormalize_Null_ShouldRejectNull() {
        assertFalse(birthDayAttribute.validate(null));
        assertThrows(IllegalArgumentException.class, () -> birthDayAttribute.normalize(null));
    }

    @Test
    void testSerialization() throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (ObjectOutputStream oos = new ObjectOutputStream(baos)) {
            oos.writeObject(birthDayAttribute);
        }

        BirthDayAttribute deserializedAttribute;
        try (ObjectInputStream ois = new ObjectInputStream(new ByteArrayInputStream(baos.toByteArray()))) {
            deserializedAttribute = (BirthDayAttribute) ois.readObject();
        }

        assertEquals(birthDayAttribute.getName(), deserializedAttribute.getName());
        assertArrayEquals(birthDayAttribute.getAliases(), deserializedAttribute.getAliases());
        VALID_VALUES.forEach((input, expected) -> {
            assertTrue(deserializedAttribute.validate(input));
            assertEquals(expected, deserializedAttribute.normalize(input));
        });
        assertFalse(deserializedAttribute.validate("32"));
    }
}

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

class BirthMonthAttributeTest {

    // Same inputs and expectations as birth_month_attribute_test.py, to keep Java and Python in parity.
    private static final Map<String, String> VALID_VALUES = Map.ofEntries(
            Map.entry("1", "01"),
            Map.entry("01", "01"),
            Map.entry("9", "09"),
            Map.entry("09", "09"),
            Map.entry("10", "10"),
            Map.entry("12", "12"),
            Map.entry("  1  ", "01"),
            Map.entry("\t12\n", "12"));

    private static final String[] INVALID_VALUES = {
            "0", "00", "13", "99", "-1", "+1", "001", "012", "1.5", "1e0", "abc", "1 2", "",
            " ", "\uFF11\uFF12", "1\u00A0" };

    private BirthMonthAttribute birthMonthAttribute;

    @BeforeEach
    void setUp() {
        birthMonthAttribute = new BirthMonthAttribute();
    }

    @Test
    void getName_ShouldReturnBirthMonth() {
        assertEquals("BirthMonth", birthMonthAttribute.getName());
    }

    @Test
    void getAliases_ShouldReturnBirthMonthAndMonthOfBirthAliases() {
        assertArrayEquals(new String[] { "BirthMonth", "MonthOfBirth" }, birthMonthAttribute.getAliases());
    }

    @Test
    void validateAndNormalize_ValidMonth_ShouldAcceptAndPadToTwoDigits() {
        VALID_VALUES.forEach((input, expected) -> {
            assertTrue(birthMonthAttribute.validate(input), "Should be valid: [" + input + "]");
            assertEquals(expected, birthMonthAttribute.normalize(input), "Normalized value for: [" + input + "]");
        });
    }

    @Test
    void validateAndNormalize_InvalidMonth_ShouldRejectWithoutCoercion() {
        for (String input : INVALID_VALUES) {
            assertFalse(birthMonthAttribute.validate(input), "Should be invalid: [" + input + "]");
            assertThrows(IllegalArgumentException.class, () -> birthMonthAttribute.normalize(input),
                    "Normalize should reject: [" + input + "]");
        }
    }

    @Test
    void validateAndNormalize_Null_ShouldRejectNull() {
        assertFalse(birthMonthAttribute.validate(null));
        assertThrows(IllegalArgumentException.class, () -> birthMonthAttribute.normalize(null));
    }

    @Test
    void testSerialization() throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (ObjectOutputStream oos = new ObjectOutputStream(baos)) {
            oos.writeObject(birthMonthAttribute);
        }

        BirthMonthAttribute deserializedAttribute;
        try (ObjectInputStream ois = new ObjectInputStream(new ByteArrayInputStream(baos.toByteArray()))) {
            deserializedAttribute = (BirthMonthAttribute) ois.readObject();
        }

        assertEquals(birthMonthAttribute.getName(), deserializedAttribute.getName());
        assertArrayEquals(birthMonthAttribute.getAliases(), deserializedAttribute.getAliases());
        VALID_VALUES.forEach((input, expected) -> {
            assertTrue(deserializedAttribute.validate(input));
            assertEquals(expected, deserializedAttribute.normalize(input));
        });
        assertFalse(deserializedAttribute.validate("13"));
    }
}

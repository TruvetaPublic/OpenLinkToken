/* SPDX-License-Identifier: MIT */
package org.openlinktoken.attributes.person;

import java.util.regex.Pattern;

import org.openlinktoken.attributes.general.StringAttribute;

/**
 * Represents the birth month attribute.
 *
 * This class extends StringAttribute and provides functionality for working with
 * birth month fields. It recognizes "BirthMonth" and "MonthOfBirth" as valid
 * aliases for this attribute type.
 *
 * The attribute accepts a one- or two-digit month from 1 through 12, optionally
 * zero-padded and surrounded by whitespace, and normalizes it to exactly two
 * digits (for example, "1" and "01" both normalize to "01").
 */
public class BirthMonthAttribute extends StringAttribute {

    private static final String NAME = "BirthMonth";
    private static final String[] ALIASES = new String[] { NAME, "MonthOfBirth" };

    /**
     * Regular expression for a valid birth month.
     *
     * The whitespace and digit classes are spelled out as ASCII so that the Java
     * and Python implementations accept exactly the same inputs; Python's
     * {@code \d} and {@code \s} also match non-ASCII digits and spaces.
     * Format and range are checked together, so values such as {@code 0},
     * {@code 13}, {@code +1}, and {@code 001} are rejected rather than coerced.
     */
    private static final Pattern MONTH_PATTERN =
            Pattern.compile("^[ \\t\\n\\x0B\\f\\r]*(0?[1-9]|1[0-2])[ \\t\\n\\x0B\\f\\r]*$");

    /** {@inheritDoc} The canonical attribute name is {@code "BirthMonth"}. */
    @Override
    public String getName() {
        return NAME;
    }

    /** {@inheritDoc} Accepts {@code "BirthMonth"} and {@code "MonthOfBirth"}. */
    @Override
    public String[] getAliases() {
        return ALIASES;
    }

    /**
     * Validates that the raw value is a month from 1 through 12.
     *
     * @param value the birth month to validate
     * @return {@code true} if the value is a month from 1 through 12
     */
    @Override
    public boolean validate(String value) {
        return super.validate(value) && MONTH_PATTERN.matcher(value).matches();
    }

    /**
     * Trims a valid month and zero-pads it to two digits.
     *
     * @param value the birth month to normalize
     * @return the month as two digits, from {@code "01"} through {@code "12"}
     * @throws IllegalArgumentException if the value is {@code null} or is not a month from 1 through 12
     */
    @Override
    public String normalize(String value) {
        // Validate the raw value first: Java trim() and Python strip() remove different characters.
        if (!validate(value)) {
            throw new IllegalArgumentException("Invalid birth month: " + value);
        }

        String month = super.normalize(value);
        return month.length() == 1 ? "0" + month : month;
    }

}

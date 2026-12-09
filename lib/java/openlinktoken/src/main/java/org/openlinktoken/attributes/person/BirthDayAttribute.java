/* SPDX-License-Identifier: MIT */
package org.openlinktoken.attributes.person;

import java.util.regex.Pattern;

import org.openlinktoken.attributes.general.StringAttribute;

/**
 * Represents the birth day-of-month attribute.
 *
 * This class extends StringAttribute and provides functionality for working with
 * the day-of-month component of a birth date. It recognizes "BirthDay" and
 * "DayOfBirth" as valid aliases for this attribute type.
 *
 * The attribute accepts a one- or two-digit day from 1 through 31, optionally
 * zero-padded and surrounded by whitespace, and normalizes it to exactly two
 * digits (for example, "1" and "01" both normalize to "01"). The day is
 * validated on its own and is not checked against a month or year.
 */
public class BirthDayAttribute extends StringAttribute {

    private static final String NAME = "BirthDay";
    private static final String[] ALIASES = new String[] { NAME, "DayOfBirth" };

    /**
     * Accepts only ASCII digits and surrounding ASCII whitespace.
     * Format and range are checked together.
     */
    private static final Pattern DAY_PATTERN =
            Pattern.compile("^[ \\t\\n\\x0B\\f\\r]*(0?[1-9]|[12][0-9]|3[01])[ \\t\\n\\x0B\\f\\r]*$");

    /** {@inheritDoc} The canonical attribute name is {@code "BirthDay"}. */
    @Override
    public String getName() {
        return NAME;
    }

    /** {@inheritDoc} Accepts {@code "BirthDay"} and {@code "DayOfBirth"}. */
    @Override
    public String[] getAliases() {
        return ALIASES;
    }

    /**
     * Validates that the raw value is a day of the month from 1 through 31.
     *
     * @param value the birth day of the month to validate
     * @return {@code true} if the value is a day from 1 through 31
     */
    @Override
    public boolean validate(String value) {
        return super.validate(value) && DAY_PATTERN.matcher(value).matches();
    }

    /**
     * Trims a valid day of the month and zero-pads it to two digits.
     *
     * @param value the birth day of the month to normalize
     * @return the day as two digits, from {@code "01"} through {@code "31"}
     * @throws IllegalArgumentException if the value is {@code null} or is not a day from 1 through 31
     */
    @Override
    public String normalize(String value) {
        // Validate before trimming so unsupported whitespace is not silently accepted.
        if (value == null || !DAY_PATTERN.matcher(value).matches()) {
            throw new IllegalArgumentException("Invalid birth day: " + value);
        }

        String day = super.normalize(value);
        return day.length() == 1 ? "0" + day : day;
    }

}

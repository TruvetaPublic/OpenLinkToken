/* SPDX-License-Identifier: MIT */
package org.openlinktoken.attributes.person;

import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.openlinktoken.attributes.BaseAttribute;
import org.openlinktoken.attributes.validation.RegexValidator;

/**
 * Represents the birth month attribute.
 *
 * This class extends BaseAttribute and provides functionality for working with
 * birth month fields. It recognizes "BirthMonth" and "MonthOfBirth" as valid
 * aliases for this attribute type.
 *
 * The attribute accepts a one- or two-digit month from 1 through 12, optionally
 * zero-padded and surrounded by whitespace, and normalizes it to exactly two
 * digits (for example, "1" and "01" both normalize to "01").
 */
public class BirthMonthAttribute extends BaseAttribute {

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
    private static final String MONTH_REGEX = "^[ \\t\\n\\x0B\\f\\r]*(0?[1-9]|1[0-2])[ \\t\\n\\x0B\\f\\r]*$";
    private static final Pattern MONTH_PATTERN = Pattern.compile(MONTH_REGEX);

    /** Creates a birth-month attribute that accepts months 1 through 12. */
    public BirthMonthAttribute() {
        super(List.of(new RegexValidator(MONTH_REGEX)));
    }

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
     * Trims the value and zero-pads a valid month to two digits.
     *
     * @param value the birth month to normalize
     * @return the month as two digits, from {@code "01"} through {@code "12"}
     * @throws IllegalArgumentException if the value is {@code null} or is not a month from 1 through 12
     */
    @Override
    public String normalize(String value) {
        if (value == null) {
            throw new IllegalArgumentException("Birth month value cannot be null");
        }

        Matcher matcher = MONTH_PATTERN.matcher(value);
        if (!matcher.matches()) {
            throw new IllegalArgumentException("Invalid birth month: " + value);
        }

        String month = matcher.group(1);
        return month.length() == 1 ? "0" + month : month;
    }

}

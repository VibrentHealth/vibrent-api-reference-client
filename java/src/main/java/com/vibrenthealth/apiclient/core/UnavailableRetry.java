package com.vibrenthealth.apiclient.core;

import okhttp3.Response;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.time.Duration;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;

/**
 * Retries a request that the API answered with 503 Service Unavailable.
 *
 * <p>The API returns 503 with a {@code Retry-After} header when the export service is briefly unavailable
 * (for example while it restarts) and the request was not accepted, so retrying it is safe. The wait comes
 * from {@code Retry-After} (seconds or an HTTP date), capped at {@code maxWaitSeconds}. No other response
 * or error is retried: after a 500 or a timeout the request may already have been processed.
 */
final class UnavailableRetry {
    private static final Logger logger = LoggerFactory.getLogger(UnavailableRetry.class);
    private static final int SERVICE_UNAVAILABLE = 503;

    /** One attempt of the request. Build the request inside it, so each attempt gets a current token. */
    interface Attempt {
        Response execute() throws IOException;
    }

    /** Waits between attempts. Replaced in tests so they don't sleep. */
    interface Sleeper {
        void sleep(long millis) throws InterruptedException;
    }

    private final int maxRetries;
    private final int maxWaitSeconds;
    private final Sleeper sleeper;

    UnavailableRetry(int maxRetries, int maxWaitSeconds, Sleeper sleeper) {
        this.maxRetries = Math.max(0, maxRetries);
        this.maxWaitSeconds = Math.max(0, maxWaitSeconds);
        this.sleeper = sleeper;
    }

    /**
     * Run the attempt, repeating it after the Retry-After wait while the API answers 503 and retries are left.
     * Returns the last response, which may still be a 503 when the retries run out.
     */
    Response execute(String description, Attempt attempt) throws IOException {
        for (int retry = 0; ; retry++) {
            Response response = attempt.execute();
            if (response.code() != SERVICE_UNAVAILABLE || retry >= maxRetries) {
                return response;
            }
            int waitSeconds = retryWaitSeconds(response.header("Retry-After"));
            response.close();
            logger.warn("Service temporarily unavailable (503) for {}; retry {}/{} in {}s",
                    description, retry + 1, maxRetries, waitSeconds);
            try {
                sleeper.sleep(waitSeconds * 1000L);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IOException("Interrupted while waiting to retry " + description, e);
            }
        }
    }

    /**
     * Seconds to wait before the next attempt, from a Retry-After value in seconds or as an HTTP date.
     * Falls back to {@link Constants.TimeConstants#DEFAULT_RETRY_WAIT} when the value is missing or invalid.
     */
    int retryWaitSeconds(String retryAfter) {
        int wait = Constants.TimeConstants.DEFAULT_RETRY_WAIT;
        String value = retryAfter == null ? "" : retryAfter.trim();
        if (!value.isEmpty() && value.chars().allMatch(Character::isDigit)) {
            try {
                wait = Integer.parseInt(value);
            } catch (NumberFormatException e) {
                wait = maxWaitSeconds; // more digits than an int holds: a very long wait
            }
        } else if (!value.isEmpty()) {
            try {
                ZonedDateTime retryAt = ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME);
                wait = (int) Math.max(0, Duration.between(ZonedDateTime.now(retryAt.getZone()), retryAt).getSeconds());
            } catch (DateTimeParseException e) {
                // keep the default wait
            }
        }
        return Math.min(wait, maxWaitSeconds);
    }
}

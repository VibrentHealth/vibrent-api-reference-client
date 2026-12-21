package com.vibrenthealth.apiclient.core;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.net.SocketTimeoutException;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import okhttp3.MediaType;
import okhttp3.Protocol;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.ResponseBody;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Tests for retrying requests that the API answers with 503 Service Unavailable.
 *
 * <p>The API returns 503 with a Retry-After header when the export service is briefly unavailable and the
 * request was not accepted, so the client waits and retries. No other response or error is retried: after
 * a 500 or a timeout the request may already have been processed, and a retry could duplicate the export.
 */
class UnavailableRetryTest {

    private static final String UNAVAILABLE_BODY = "{\"code\":503,\"status\":\"error\",\"message\":"
            + "\"The export service is temporarily unavailable.\",\"data\":null}";

    private final List<Long> sleeps = new ArrayList<>();
    private final UnavailableRetry retry = new UnavailableRetry(5, 120, sleeps::add);

    @AfterEach
    void clearInterruptFlag() {
        Thread.interrupted();
    }

    @Test
    void retriesA503AfterRetryAfterAndReturnsTheNextResponse() throws IOException {
        Deque<Response> responses = queue(response(503, "60"), response(200, null));

        Response result = retry.execute("POST /export", responses::pop);

        assertEquals(200, result.code());
        assertTrue(responses.isEmpty());
        assertEquals(List.of(60_000L), sleeps);
    }

    @Test
    void returnsTheLast503WhenTheOutageOutlastsAllRetries() throws IOException {
        int[] calls = {0};

        Response result = retry.execute("POST /export", () -> {
            calls[0]++;
            return response(503, "60");
        });

        assertEquals(503, result.code());
        assertEquals("The export service is temporarily unavailable.",
                new com.fasterxml.jackson.databind.ObjectMapper().readTree(result.body().string()).get("message").asText());
        assertEquals(6, calls[0]); // first attempt + 5 retries
        assertEquals(5, sleeps.size());
    }

    @Test
    void doesNotRetryA500() throws IOException {
        int[] calls = {0};

        Response result = retry.execute("POST /export", () -> {
            calls[0]++;
            return response(500, null);
        });

        assertEquals(500, result.code());
        assertEquals(1, calls[0]);
        assertTrue(sleeps.isEmpty());
    }

    @Test
    void doesNotRetryATimeout() {
        // The request may have been processed before the response was lost.
        int[] calls = {0};
        SocketTimeoutException timeout = new SocketTimeoutException("timeout");

        IOException thrown = assertThrows(IOException.class, () -> retry.execute("POST /export", () -> {
            calls[0]++;
            throw timeout;
        }));

        assertSame(timeout, thrown);
        assertEquals(1, calls[0]);
        assertTrue(sleeps.isEmpty());
    }

    @Test
    void retriesCanBeTurnedOff() throws IOException {
        UnavailableRetry noRetry = new UnavailableRetry(0, 120, sleeps::add);
        int[] calls = {0};

        Response result = noRetry.execute("POST /export", () -> {
            calls[0]++;
            return response(503, "60");
        });

        assertEquals(503, result.code());
        assertEquals(1, calls[0]);
        assertTrue(sleeps.isEmpty());
    }

    @Test
    void interruptWhileWaitingStopsWithAnIOExceptionAndKeepsTheInterruptFlag() {
        UnavailableRetry interrupted = new UnavailableRetry(5, 120, millis -> {
            throw new InterruptedException("stopping");
        });

        assertThrows(IOException.class, () -> interrupted.execute("POST /export", () -> response(503, "60")));
        assertTrue(Thread.currentThread().isInterrupted());
    }

    @Test
    void retryAfterInSecondsIsUsed() {
        assertEquals(30, retry.retryWaitSeconds("30"));
        assertEquals(0, retry.retryWaitSeconds("0"));
    }

    @Test
    void retryAfterIsCappedAtTheMaximumWait() {
        assertEquals(120, retry.retryWaitSeconds("3600"));
        assertEquals(120, retry.retryWaitSeconds("99999999999999"));
    }

    @Test
    void missingOrInvalidRetryAfterUsesTheDefaultWait() {
        assertEquals(60, retry.retryWaitSeconds(null));
        assertEquals(60, retry.retryWaitSeconds(""));
        assertEquals(60, retry.retryWaitSeconds("soon"));
        assertEquals(60, retry.retryWaitSeconds("-5"));
    }

    @Test
    void retryAfterAsAnHttpDateIsSupported() {
        String in30Seconds = DateTimeFormatter.RFC_1123_DATE_TIME.format(ZonedDateTime.now(ZoneOffset.UTC).plusSeconds(30));

        int wait = retry.retryWaitSeconds(in30Seconds);

        assertTrue(wait >= 25 && wait <= 30, "wait was " + wait);
    }

    @Test
    void httpDateInThePastMeansNoWait() {
        String past = DateTimeFormatter.RFC_1123_DATE_TIME.format(ZonedDateTime.now(ZoneOffset.UTC).minusMinutes(5));

        assertEquals(0, retry.retryWaitSeconds(past));
    }

    private static Deque<Response> queue(Response... responses) {
        return new ArrayDeque<>(List.of(responses));
    }

    private static Response response(int code, String retryAfter) {
        Response.Builder builder = new Response.Builder()
                .request(new Request.Builder().url("https://api.example.com/api/ext/export/ehr/1/request").build())
                .protocol(Protocol.HTTP_1_1)
                .code(code)
                .message("status " + code)
                .body(ResponseBody.create(code == 503 ? UNAVAILABLE_BODY : "{}", MediaType.get("application/json")));
        if (retryAfter != null) {
            builder.header("Retry-After", retryAfter);
        }
        return builder.build();
    }
}

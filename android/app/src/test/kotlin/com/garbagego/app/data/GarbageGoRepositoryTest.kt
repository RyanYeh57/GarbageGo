package com.garbagego.app.data

import com.garbagego.app.data.api.ChatToolName
import com.garbagego.app.data.api.EtaStatus
import com.garbagego.app.data.api.GeocodeLevel
import com.garbagego.app.data.api.Risk
import com.garbagego.app.data.api.WalkMethod
import com.garbagego.app.data.api.WasteKind
import com.garbagego.app.data.api.createGarbageGoApi
import com.garbagego.app.data.api.createHttpClient
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.OffsetDateTime
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.SocketEffect
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** 用 MockWebServer 驗證解析與錯誤轉換。這不是真實 API 的整合測試。 */
class GarbageGoRepositoryTest {

    private val server = MockWebServer()
    private lateinit var settings: FakeSettingsStore
    private lateinit var repository: GarbageGoRepository
    private val origin = Origin(24.148, 120.674)

    @Before
    fun setUp() {
        server.start()
        settings = FakeSettingsStore(Settings(server.url("/").toString(), null))
        repository = GarbageGoRepository(settings, { createGarbageGoApi(it, createHttpClient()) })
    }

    @After
    fun tearDown() = server.close()

    private fun reply(body: String, code: Int = 200) =
        server.enqueue(MockResponse.Builder().code(code).body(body).setHeader("Content-Type", "application/json").build())

    private fun <T> ApiResult<T>.value(): T = (this as ApiResult.Ok).value
    private fun <T> ApiResult<T>.error(): ApiError = (this as ApiResult.Failed).error

    @Test
    fun `parses nearby stops and sends the query`() = runBlocking {
        reply(
            """[{"id": 1001, "area": "西區", "village": "示範里", "address": "臺中市西區示範路1號",
              "lat": 24.1481, "lon": 120.6742, "geocode_level": "approx_nearby_number",
              "today_slots": [{"kind": "general", "start": "19:00:00", "end": "19:10:00"}],
              "distance_m": 75, "new_field": 1}]""",
        )

        val stop = repository.nearby(origin, radiusM = 2000).value().single()

        assertEquals(GeocodeLevel.ApproxNearbyNumber, stop.geocodeLevel)
        assertEquals(WasteKind.General, stop.todaySlots.single().kind)
        assertEquals(LocalTime.of(19, 0), stop.todaySlots.single().start)
        assertEquals("/stops/nearby?lat=24.148&lon=120.674&radius=2000", server.takeRequest().target)
    }

    @Test
    fun `unknown enum values do not break parsing`() = runBlocking {
        reply("""{"status": "teleported", "eta": null, "scheduled_start": null}""")

        assertEquals(EtaStatus.Unknown, repository.eta(1).value().status)
    }

    @Test
    fun `parses every documented eta status`() = runBlocking {
        val expected = mapOf(
            "live" to EtaStatus.Live, "historical" to EtaStatus.Historical, "schedule_only" to EtaStatus.ScheduleOnly,
            "stale" to EtaStatus.Stale, "passed" to EtaStatus.Passed, "maybe_passed" to EtaStatus.MaybePassed,
            "no_data" to EtaStatus.NoData,
        )
        for ((wire, status) in expected) {
            reply("""{"status": "$wire"}""")
            assertEquals(status, repository.eta(1).value().status)
        }
    }

    @Test
    fun `parses a recommendation`() = runBlocking {
        reply(
            """{"at": "2026-11-24T18:00:00+08:00",
             "primary": {"stop": {"id": 1001, "area": "西區", "village": "示範里", "address": "示範路1號", "lat": 24.1,
                "lon": 120.6, "geocode_level": "exact", "today_slots": [], "distance_m": 75},
               "walk": {"duration_s": 120, "distance_m": 100, "method": "fallback"},
               "eta": {"status": "live", "eta": "2026-11-24T19:10:00+08:00", "data_time": "2026-11-24T18:55:00+08:00"},
               "slack_s": null, "feasible": true, "risks": ["walk_fallback", "brand_new_risk"], "reason": "走路 2 分鐘。"},
             "alternatives": [], "message": null}""",
        )

        val primary = repository.recommend(origin).value().primary!!

        assertEquals(WalkMethod.Fallback, primary.walk.method)
        assertEquals(listOf(Risk.WalkFallback, Risk.Unknown), primary.risks)
        assertEquals(OffsetDateTime.parse("2026-11-24T19:10:00+08:00"), primary.eta.eta)
        assertNull(primary.slackS)
        val request = server.takeRequest()
        assertEquals("POST /recommendations", "${request.method} ${request.target}")
        val body = Json.parseToJsonElement(request.body!!.utf8()).jsonObject
        assertEquals(setOf("lat", "lon"), body.keys)
    }

    @Test
    fun `simulated time is sent as local time`() = runBlocking {
        settings.value.value = settings.value.value.copy(simulatedAt = LocalDateTime.of(2026, 11, 24, 18, 50))
        reply("""{"at": "2026-11-24T18:50:00+08:00", "primary": null, "alternatives": [], "message": "沒有"}""")
        reply("""{"status": "no_data"}""")

        assertEquals("沒有", repository.recommend(origin).value().message)
        repository.eta(7)

        val body = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals("2026-11-24T18:50:00", body.getValue("at").jsonPrimitive.content)
        assertEquals("/stops/7/eta?at=2026-11-24T18%3A50%3A00", server.takeRequest().target)
    }

    @Test
    fun `parses a chat answer and pulls out the recommended stop`() = runBlocking {
        reply(
            """{"reply": "建議去示範路1號。", "tool_results": [
              {"tool": "recommend_stops", "input": {}, "result": {"at": "2026-12-07T18:00:00+08:00", "primary": null, "alternatives": []}},
              {"tool": "nearby_stops", "input": {"radius_m": 500}, "error": "timeout"},
              {"tool": "something_new", "input": {}, "result": [1, 2]}],
             "at": "2026-12-07T18:00:00+08:00"}""",
        )

        val answer = repository.chat("現在去哪倒？", origin).value()

        assertEquals("建議去示範路1號。", answer.reply)
        assertEquals(
            listOf(ChatToolName.RecommendStops, ChatToolName.NearbyStops, ChatToolName.Unknown),
            answer.toolResults.map { it.tool },
        )
        assertNull(answer.recommendation()!!.primary)
    }

    @Test
    fun `maps http errors`() = runBlocking {
        reply("""{"error": {"code": "stop_not_found", "message": "Not Found"}}""", 404)
        assertEquals(ApiError.NotFound, repository.stop(999_999_999).error())

        reply("""{"error": {"code": "rate_limited", "message": "busy"}}""", 429)
        assertEquals(ApiError.RateLimited, repository.chat("hi", origin).error())

        reply("""{"error": {"code": "chat_unavailable", "message": "no key"}}""", 503)
        assertEquals(ApiError.Server(503), repository.chat("hi", origin).error())

        reply("Internal Server Error", 500)
        assertEquals(ApiError.Server(500), repository.recommend(origin).error())
    }

    @Test
    fun `a body that is not the expected json is a bad response`() = runBlocking {
        reply("<html>tunnel</html>")
        assertEquals(ApiError.BadResponse, repository.health().error())

        reply("""{"status": "live", "eta": "tomorrow"}""")
        assertEquals(ApiError.BadResponse, repository.eta(1).error())
    }

    @Test
    fun `no server is unreachable`() = runBlocking {
        server.close()

        assertEquals(ApiError.Unreachable, repository.health().error())
    }

    @Test
    fun `an idle connection closed by the server is replaced without an error`() = runBlocking {
        val ok = """{"status": "ok", "db": "ok"}"""
        server.enqueue(MockResponse.Builder().body(ok).onResponseEnd(SocketEffect.ShutdownConnection).build())
        server.enqueue(MockResponse.Builder().body(ok).build())

        assertTrue(repository.health().value().isDatabaseOk)
        delay(200)
        assertTrue(repository.health().value().isDatabaseOk)
    }

    @Test
    fun `chat is never sent twice, even when the connection drops`() = runBlocking {
        val answer = """{"reply": "好的。", "tool_results": [], "at": "2026-12-07T18:00:00+08:00"}"""
        server.enqueue(MockResponse.Builder().onResponseStart(SocketEffect.ShutdownConnection).build())
        server.enqueue(MockResponse.Builder().body(answer).build())

        assertEquals(ApiError.Unreachable, repository.chat("現在去哪倒？", origin).error())
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `chat survives an idle connection closed by the server`() = runBlocking {
        val answer = """{"reply": "好的。", "tool_results": [], "at": "2026-12-07T18:00:00+08:00"}"""
        server.enqueue(
            MockResponse.Builder().body("""{"status": "ok", "db": "ok"}""").onResponseEnd(SocketEffect.ShutdownConnection).build(),
        )
        server.enqueue(MockResponse.Builder().body(answer).build())

        repository.health()
        delay(200)
        assertEquals("好的。", repository.chat("現在去哪倒？", origin).value().reply)
    }

    @Test
    fun `slow server times out`() = runBlocking {
        val impatient = GarbageGoRepository(settings, { createGarbageGoApi(it, createHttpClient()) }, timeoutScale = 0.01)
        server.enqueue(MockResponse.Builder().body("{}").headersDelay(2_000, java.util.concurrent.TimeUnit.MILLISECONDS).build())

        val started = System.nanoTime()
        assertEquals(ApiError.Timeout, impatient.health().error())
        assertTrue((System.nanoTime() - started) / 1_000_000 < 1_500.milliseconds.inWholeMilliseconds)
    }

    @Test
    fun `changing the base url takes effect on the next call`() = runBlocking {
        MockWebServer().use { other ->
            other.start()
            other.enqueue(MockResponse.Builder().body("""{"status": "ok", "db": "ok", "latest_gps_at": null}""").build())

            settings.value.value = Settings(other.url("/").toString(), null)

            assertTrue(repository.health().value().isDatabaseOk)
            assertEquals(1, other.requestCount)
            assertEquals(0, server.requestCount)
        }
    }
}

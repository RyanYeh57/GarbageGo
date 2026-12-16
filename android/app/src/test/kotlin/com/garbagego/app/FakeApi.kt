package com.garbagego.app

import com.garbagego.app.data.FakeSettingsStore
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.Origin
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.api.ChatRequest
import com.garbagego.app.data.api.ChatResponse
import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.GarbageGoApi
import com.garbagego.app.data.api.Health
import com.garbagego.app.data.api.RecommendationRequest
import com.garbagego.app.data.api.RecommendationResponse
import com.garbagego.app.data.api.StopCandidate
import com.garbagego.app.data.api.StopDetail
import com.garbagego.app.data.api.WalkRoute
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.rules.TestWatcher
import org.junit.runner.Description
import retrofit2.HttpException
import retrofit2.Response

class FakeApi : GarbageGoApi {
    var health: suspend () -> Health = { Health("ok", at("18:48")) }
    var nearby: suspend (Double, Double) -> List<StopCandidate> =
        { _, _ -> listOf(stop(1, 75), stop(2, 180), stop(3, 220), stop(4, 900)) }
    var stop: suspend (Long) -> StopDetail = { stopDetail(it) }
    var eta: suspend (Long) -> EtaEstimate = { liveEta }
    var walk: suspend () -> WalkRoute = { walkRoute }
    var recommend: suspend () -> RecommendationResponse = { recommendation() }
    var chat: suspend (String) -> ChatResponse = { ChatResponse("好的。", emptyList(), at("18:50")) }
    var recommendCalls = 0
    val questions = mutableListOf<String>()

    override suspend fun health() = health.invoke()
    override suspend fun nearby(lat: Double, lon: Double, radiusM: Int, at: String?) = nearby.invoke(lat, lon)
    override suspend fun stop(id: Long) = stop.invoke(id)
    override suspend fun eta(id: Long, at: String?) = eta.invoke(id)
    override suspend fun walk(fromLat: Double, fromLon: Double, toLat: Double, toLon: Double) = walk.invoke()
    override suspend fun recommend(request: RecommendationRequest): RecommendationResponse {
        recommendCalls++
        return recommend.invoke()
    }

    override suspend fun chat(request: ChatRequest): ChatResponse {
        questions += request.message
        return chat.invoke(request.message)
    }
}

fun httpError(code: Int) = HttpException(Response.error<Unit>(code, "".toResponseBody()))

val taichung = Origin(24.148, 120.674)

class Env(origin: Origin? = taichung) {
    val api = FakeApi()
    val settings = FakeSettingsStore()
    val session = SessionStore().apply { origin?.let(::setOrigin) }
    val repository = GarbageGoRepository(settings, { api })
}

@OptIn(ExperimentalCoroutinesApi::class)
class MainDispatcherRule : TestWatcher() {
    val dispatcher = UnconfinedTestDispatcher()
    override fun starting(description: Description) = Dispatchers.setMain(dispatcher)
    override fun finished(description: Description) = Dispatchers.resetMain()
}

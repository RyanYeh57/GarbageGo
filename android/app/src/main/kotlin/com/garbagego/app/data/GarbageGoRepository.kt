package com.garbagego.app.data

import com.garbagego.app.data.api.ChatRequest
import com.garbagego.app.data.api.ChatResponse
import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.GarbageGoApi
import com.garbagego.app.data.api.Health
import com.garbagego.app.data.api.RecommendationRequest
import com.garbagego.app.data.api.RecommendationResponse
import com.garbagego.app.data.api.Stop
import com.garbagego.app.data.api.StopCandidate
import com.garbagego.app.data.api.StopDetail
import com.garbagego.app.data.api.WalkRoute
import java.io.IOException
import java.time.DateTimeException
import java.time.format.DateTimeFormatter
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withTimeoutOrNull
import retrofit2.HttpException

/**
 * 後端 API 的唯一入口：每次呼叫都讀目前的設定，改網址不用重開 App。
 * 逾時照 docs/architecture/app-integration.md §5.2；不自動重試（`/chat` 重試會吃掉全站額度）。
 */
class GarbageGoRepository(
    private val settings: SettingsStore,
    private val createApi: (baseUrl: String) -> GarbageGoApi,
    private val timeoutScale: Double = 1.0,
) {
    private var current: Pair<String, GarbageGoApi>? = null

    suspend fun health(): ApiResult<Health> = call(10.seconds) { api, _ -> api.health() }

    suspend fun nearby(origin: Origin, radiusM: Int): ApiResult<List<StopCandidate>> =
        call(10.seconds) { api, at -> api.nearby(origin.lat, origin.lon, radiusM, at) }

    suspend fun stop(id: Long): ApiResult<StopDetail> = call(10.seconds) { api, _ -> api.stop(id) }

    suspend fun eta(id: Long): ApiResult<EtaEstimate> = call(10.seconds) { api, at -> api.eta(id, at) }

    suspend fun walk(from: Origin, to: Stop): ApiResult<WalkRoute> =
        call(15.seconds) { api, _ -> api.walk(from.lat, from.lon, to.lat, to.lon) }

    suspend fun recommend(origin: Origin): ApiResult<RecommendationResponse> =
        call(20.seconds) { api, at -> api.recommend(RecommendationRequest(origin.lat, origin.lon, at)) }

    suspend fun chat(message: String, origin: Origin): ApiResult<ChatResponse> =
        call(60.seconds) { api, at -> api.chat(ChatRequest(message, origin.lat, origin.lon, at)) }

    private suspend fun <T : Any> call(
        timeout: Duration,
        block: suspend (api: GarbageGoApi, at: String?) -> T,
    ): ApiResult<T> = try {
        val settings = settings.settings.first()
        val at = settings.simulatedAt?.format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss"))
        withTimeoutOrNull(timeout * timeoutScale) { ApiResult.Ok(block(api(settings.baseUrl), at)) }
            ?: ApiResult.Failed(ApiError.Timeout)
    } catch (e: HttpException) {
        ApiResult.Failed(
            when (e.code()) {
                404 -> ApiError.NotFound
                429 -> ApiError.RateLimited
                else -> ApiError.Server(e.code())
            },
        )
    } catch (_: IOException) {
        ApiResult.Failed(ApiError.Unreachable)
    } catch (_: IllegalArgumentException) { // SerializationException，或設定裡的網址不合法
        ApiResult.Failed(ApiError.BadResponse)
    } catch (_: DateTimeException) {
        ApiResult.Failed(ApiError.BadResponse)
    }

    private fun api(baseUrl: String): GarbageGoApi {
        current?.let { (url, api) -> if (url == baseUrl) return api }
        return createApi(baseUrl).also { current = baseUrl to it }
    }
}

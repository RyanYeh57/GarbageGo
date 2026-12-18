package com.garbagego.app.data.api

import java.util.concurrent.TimeUnit
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.json.Json
import okhttp3.ConnectionPool
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface GarbageGoApi {
    @GET("health")
    suspend fun health(): Health

    @GET("stops/nearby")
    suspend fun nearby(
        @Query("lat") lat: Double,
        @Query("lon") lon: Double,
        @Query("radius") radiusM: Int,
        @Query("at") at: String?,
    ): List<StopCandidate>

    @GET("stops/{id}")
    suspend fun stop(@Path("id") id: Long): StopDetail

    @GET("stops/{id}/eta")
    suspend fun eta(@Path("id") id: Long, @Query("at") at: String?): EtaEstimate

    @GET("routes/walk")
    suspend fun walk(
        @Query("from_lat") fromLat: Double,
        @Query("from_lon") fromLon: Double,
        @Query("to_lat") toLat: Double,
        @Query("to_lon") toLon: Double,
    ): WalkRoute

    @POST("recommendations")
    suspend fun recommend(@Body request: RecommendationRequest): RecommendationResponse

    @POST("chat")
    suspend fun chat(@Body request: ChatRequest): ChatResponse
}

@OptIn(ExperimentalSerializationApi::class)
val ApiJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
}

/**
 * 每支 API 的逾時由 GarbageGoRepository 控制；這裡只要比最久的 `/chat` 長就好。
 * 不裝 logging interceptor：網址裡有使用者的座標。
 */
fun createHttpClient(): OkHttpClient = OkHttpClient.Builder()
    .connectTimeout(10, TimeUnit.SECONDS)
    .readTimeout(65, TimeUnit.SECONDS)
    .build()

/**
 * `/chat` 重送會多花一次 AI 額度，所以關掉 OkHttp 的自動復原。關掉後，用到伺服器已經關閉的閒置連線
 * 會直接失敗，因此每次都開新連線（不重用）。
 */
private fun OkHttpClient.neverResending(): OkHttpClient = newBuilder()
    .retryOnConnectionFailure(false)
    .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
    .build()

fun createGarbageGoApi(baseUrl: String, client: OkHttpClient): GarbageGoApi {
    val chatClient = client.neverResending()
    return Retrofit.Builder()
        .baseUrl(baseUrl.trimEnd('/') + "/")
        .callFactory { request ->
            (if (request.url.pathSegments.last() == "chat") chatClient else client).newCall(request)
        }
        .addConverterFactory(ApiJson.asConverterFactory("application/json".toMediaType()))
        .build()
        .create(GarbageGoApi::class.java)
}

package com.garbagego.app.data.api

import java.time.LocalTime
import java.time.OffsetDateTime
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.decodeFromJsonElement

// 欄位以 docs/architecture/api-reference.md 為準。

interface WireEnum {
    val wire: String
}

/** 後端之後可能加新值：不認得的一律轉成 [unknown]，不讓整包解析失敗。 */
abstract class WireEnumSerializer<E>(
    name: String,
    private val values: List<E>,
    private val unknown: E,
) : KSerializer<E> where E : Enum<E>, E : WireEnum {
    override val descriptor = PrimitiveSerialDescriptor(name, PrimitiveKind.STRING)
    override fun serialize(encoder: Encoder, value: E) = encoder.encodeString(value.wire)
    override fun deserialize(decoder: Decoder): E {
        val wire = decoder.decodeString()
        return values.find { it.wire == wire } ?: unknown
    }
}

@Serializable(WasteKindSerializer::class)
enum class WasteKind(override val wire: String) : WireEnum {
    General("general"), Recycle("recycle"), Unknown("")
}

object WasteKindSerializer : WireEnumSerializer<WasteKind>("WasteKind", WasteKind.entries, WasteKind.Unknown)

@Serializable(EtaStatusSerializer::class)
enum class EtaStatus(override val wire: String) : WireEnum {
    Live("live"),
    Historical("historical"),
    ScheduleOnly("schedule_only"),
    Stale("stale"),
    Passed("passed"),
    MaybePassed("maybe_passed"),
    NoData("no_data"),
    Unknown(""),
}

object EtaStatusSerializer : WireEnumSerializer<EtaStatus>("EtaStatus", EtaStatus.entries, EtaStatus.Unknown)

@Serializable(GeocodeLevelSerializer::class)
enum class GeocodeLevel(override val wire: String) : WireEnum {
    Exact("exact"),
    ApproxSuffix("approx_suffix"),
    ApproxBaseNumber("approx_base_number"),
    ApproxNearbyNumber("approx_nearby_number"),
    Unknown(""),
}

object GeocodeLevelSerializer :
    WireEnumSerializer<GeocodeLevel>("GeocodeLevel", GeocodeLevel.entries, GeocodeLevel.Unknown)

@Serializable(RiskSerializer::class)
enum class Risk(override val wire: String) : WireEnum {
    GpsStale("gps_stale"),
    HistoricalOnly("historical_only"),
    ScheduleOnly("schedule_only"),
    ApproxLocation("approx_location"),
    WalkFallback("walk_fallback"),
    Unknown(""),
}

object RiskSerializer : WireEnumSerializer<Risk>("Risk", Risk.entries, Risk.Unknown)

@Serializable(WalkMethodSerializer::class)
enum class WalkMethod(override val wire: String) : WireEnum {
    Valhalla("valhalla"), Fallback("fallback"), Unknown("")
}

/** 不認得的算法當成粗估，不宣稱是真的路線。 */
object WalkMethodSerializer : WireEnumSerializer<WalkMethod>("WalkMethod", WalkMethod.entries, WalkMethod.Fallback)

@Serializable(ChatToolNameSerializer::class)
enum class ChatToolName(override val wire: String) : WireEnum {
    RecommendStops("recommend_stops"), NearbyStops("nearby_stops"), Unknown("")
}

object ChatToolNameSerializer :
    WireEnumSerializer<ChatToolName>("ChatToolName", ChatToolName.entries, ChatToolName.Unknown)

object TimeSerializer : KSerializer<LocalTime> {
    override val descriptor = PrimitiveSerialDescriptor("LocalTime", PrimitiveKind.STRING)
    override fun serialize(encoder: Encoder, value: LocalTime) = encoder.encodeString(value.toString())
    override fun deserialize(decoder: Decoder): LocalTime = LocalTime.parse(decoder.decodeString())
}

object DateTimeSerializer : KSerializer<OffsetDateTime> {
    override val descriptor = PrimitiveSerialDescriptor("OffsetDateTime", PrimitiveKind.STRING)
    override fun serialize(encoder: Encoder, value: OffsetDateTime) = encoder.encodeString(value.toString())
    override fun deserialize(decoder: Decoder): OffsetDateTime = OffsetDateTime.parse(decoder.decodeString())
}

typealias ApiTime = @Serializable(TimeSerializer::class) LocalTime
typealias ApiDateTime = @Serializable(DateTimeSerializer::class) OffsetDateTime

@Serializable
data class Health(
    val db: String,
    @SerialName("latest_gps_at") val latestGpsAt: ApiDateTime? = null,
) {
    val isDatabaseOk get() = db == "ok"
}

@Serializable
data class ScheduleSlot(val kind: WasteKind, val start: ApiTime, val end: ApiTime)

/** [weekday]：1＝星期一 … 7＝星期日。 */
@Serializable
data class WeeklySlot(val weekday: Int, val kind: WasteKind, val start: ApiTime, val end: ApiTime)

interface Stop {
    val id: Long
    val area: String
    val village: String
    val address: String
    val lat: Double
    val lon: Double
    val geocodeLevel: GeocodeLevel
}

@Serializable
data class StopCandidate(
    override val id: Long,
    override val area: String,
    override val village: String,
    override val address: String,
    override val lat: Double,
    override val lon: Double,
    @SerialName("geocode_level") override val geocodeLevel: GeocodeLevel,
    @SerialName("today_slots") val todaySlots: List<ScheduleSlot>,
    @SerialName("distance_m") val distanceM: Int,
) : Stop

@Serializable
data class StopDetail(
    override val id: Long,
    override val area: String,
    override val village: String,
    override val address: String,
    override val lat: Double,
    override val lon: Double,
    @SerialName("geocode_level") override val geocodeLevel: GeocodeLevel,
    @SerialName("car_licence") val carLicence: String,
    val weekly: List<WeeklySlot>,
) : Stop

@Serializable
data class EtaEstimate(
    val status: EtaStatus,
    val eta: ApiDateTime? = null,
    @SerialName("eta_low") val etaLow: ApiDateTime? = null,
    @SerialName("eta_high") val etaHigh: ApiDateTime? = null,
    @SerialName("data_time") val dataTime: ApiDateTime? = null,
    @SerialName("scheduled_start") val scheduledStart: ApiDateTime? = null,
    @SerialName("scheduled_end") val scheduledEnd: ApiDateTime? = null,
    val method: String? = null,
    @SerialName("seen_at") val seenAt: ApiDateTime? = null,
)

@Serializable
data class WalkEstimate(
    @SerialName("duration_s") val durationS: Int,
    @SerialName("distance_m") val distanceM: Int,
    val method: WalkMethod,
)

/** [coordinates] 是 `[lon, lat]`，經度在前。 */
@Serializable
data class WalkRoute(
    @SerialName("duration_s") val durationS: Int,
    @SerialName("distance_m") val distanceM: Int,
    val method: WalkMethod,
    val coordinates: List<List<Double>>,
)

@Serializable
data class RecommendationRequest(val lat: Double, val lon: Double, val at: String? = null)

@Serializable
data class RecommendationItem(
    val stop: StopCandidate,
    val walk: WalkEstimate,
    val eta: EtaEstimate,
    @SerialName("slack_s") val slackS: Int? = null,
    val feasible: Boolean,
    val risks: List<Risk>,
    val reason: String,
)

@Serializable
data class RecommendationResponse(
    val at: ApiDateTime,
    val primary: RecommendationItem? = null,
    val alternatives: List<RecommendationItem> = emptyList(),
    val message: String? = null,
)

@Serializable
data class ChatRequest(val message: String, val lat: Double, val lon: Double, val at: String? = null)

@Serializable
data class ChatToolResult(val tool: ChatToolName, val result: JsonElement? = null, val error: String? = null)

@Serializable
data class ChatResponse(
    val reply: String,
    @SerialName("tool_results") val toolResults: List<ChatToolResult> = emptyList(),
    val at: ApiDateTime,
) {
    /** AI 查到的推薦結果；AI 沒用這個工具或格式不符時是 null。 */
    fun recommendation(): RecommendationResponse? = toolResults
        .lastOrNull { it.tool == ChatToolName.RecommendStops && it.error == null }
        ?.result
        ?.let { runCatching { ApiJson.decodeFromJsonElement<RecommendationResponse>(it) }.getOrNull() }
}

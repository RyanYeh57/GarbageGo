package com.garbagego.app.feature.home

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.Origin
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.Settings
import com.garbagego.app.data.SettingsStore
import com.garbagego.app.data.api.RecommendationItem
import com.garbagego.app.data.stationNumber
import com.garbagego.app.domain.NEARBY_RADIUS_M
import com.garbagego.app.domain.SERVICE_RADIUS_M
import com.garbagego.app.domain.TAIPEI
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class HomeState(
    val date: LocalDate,
    /** 行政區，例如「西區」；還不知道時是 null。 */
    val area: String? = null,
    val simulatedAt: LocalDateTime? = null,
    val refreshing: Boolean = false,
    val content: HomeContent = HomeContent.Loading,
)

sealed interface HomeContent {
    data object Loading : HomeContent
    data object NeedsOrigin : HomeContent
    data class Recommended(
        val primary: RecommendationItem,
        val alternatives: List<RecommendationItem>,
        /** 500 公尺內的站，由近到遠；查不到時是 null。 */
        val nearbyIds: List<Long>?,
        val queriedAt: OffsetDateTime,
    ) : HomeContent {
        val nearbyCount: Int? get() = nearbyIds?.size
        fun numberOf(stopId: Long): String? = nearbyIds?.stationNumber(stopId)
    }

    data class Nothing(val message: String) : HomeContent
    data class Failed(val error: ApiError) : HomeContent
}

sealed interface HomeIntent {
    data object Refresh : HomeIntent

    /** 畫面回到前景。結果放太久就重查，因為「現在出發還有幾分鐘」會過期。 */
    data object Resumed : HomeIntent
    data object ChangeOrigin : HomeIntent
    data object OpenSettings : HomeIntent
    data class OpenWalk(val stopId: Long) : HomeIntent
    data class OpenStop(val stopId: Long) : HomeIntent
    data class SelectTab(val tab: Tab) : HomeIntent
}

class HomeViewModel(
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
    settings: SettingsStore,
    private val now: () -> Instant = Instant::now,
) : MviViewModel<HomeState, HomeIntent, Nav>(HomeState(LocalDate.now(TAIPEI))) {

    private data class Query(val origin: Origin?, val settings: Settings)

    private val reloads = MutableStateFlow(0)
    private var loaded: Query? = null
    private var loadedAt: Instant = Instant.MIN
    private var askedForOrigin = false

    init {
        viewModelScope.launch {
            combine(session.origin, settings.settings, reloads) { origin, settings, _ -> Query(origin, settings) }
                .collectLatest(::load)
        }
    }

    override fun onIntent(intent: HomeIntent) {
        when (intent) {
            HomeIntent.Refresh -> reloads.update { it + 1 }
            HomeIntent.Resumed -> if (loaded != null && loadedAt.plusSeconds(60) < now()) reloads.update { it + 1 }
            HomeIntent.ChangeOrigin -> emit(Nav.To(Route.Origin))
            HomeIntent.OpenSettings -> emit(Nav.To(Route.Settings))
            is HomeIntent.OpenWalk -> emit(Nav.To(Route.Walk(intent.stopId)))
            is HomeIntent.OpenStop -> emit(Nav.To(Route.StopDetail(intent.stopId)))
            is HomeIntent.SelectTab -> emit(Nav.SwitchTab(intent.tab))
        }
    }

    private suspend fun load(query: Query) {
        val simulatedAt = query.settings.simulatedAt
        val date = simulatedAt?.toLocalDate() ?: now().atZone(TAIPEI).toLocalDate()
        reduce { copy(date = date, simulatedAt = simulatedAt) }

        val origin = query.origin
        if (origin == null) {
            reduce { copy(area = null, refreshing = false, content = HomeContent.NeedsOrigin) }
            // 只問一次：之後再排進去的 Effect 會在使用者選完位置回來時，又把人導走。
            if (!askedForOrigin) emit(Nav.To(Route.Origin))
            askedForOrigin = true
            return
        }

        val keepContent = query == loaded && state.value.content !is HomeContent.Failed
        reduce { if (keepContent) copy(refreshing = true) else copy(content = HomeContent.Loading) }
        coroutineScope {
            val nearbyCall = async { repository.nearby(origin, SERVICE_RADIUS_M) }
            val recommendation = repository.recommend(origin)
            val around = (nearbyCall.await() as? ApiResult.Ok)?.value
            val nearbyIds = around?.filter { it.distanceM <= NEARBY_RADIUS_M }?.map { it.id }
            session.nearbyIds.value = nearbyIds.orEmpty()

            val content = when (recommendation) {
                is ApiResult.Failed -> {
                    session.recommendation.value = null
                    HomeContent.Failed(recommendation.error)
                }

                is ApiResult.Ok -> {
                    val result = recommendation.value
                    session.recommendation.value = result
                    when {
                        result.primary != null ->
                            HomeContent.Recommended(result.primary, result.alternatives, nearbyIds, result.at)

                        around?.isEmpty() == true ->
                            HomeContent.Nothing("這個位置 2 公里內沒有收運點。目前只提供臺中市的清運資料，請換個出發地點。")

                        else -> HomeContent.Nothing(
                            result.message ?: "附近 500 公尺內，依目前的步行時間與班次，沒有能趕上的收運點。",
                        )
                    }
                }
            }
            val area = when {
                around == null -> (content as? HomeContent.Recommended)?.primary?.stop?.area
                around.isEmpty() -> "不在服務範圍"
                else -> around.first().area
            }
            loaded = query
            loadedAt = now()
            reduce { copy(area = area, refreshing = false, content = content) }
        }
    }
}

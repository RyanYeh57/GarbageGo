package com.garbagego.app.feature.nearby

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Tab
import com.garbagego.app.domain.nearbyCountText
import com.garbagego.app.domain.nearbyRangeText
import com.garbagego.app.feature.stop.StopRole
import com.garbagego.app.ui.components.AreaButton
import com.garbagego.app.ui.components.BottomBar
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.ErrorContent
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.LoadingContent
import com.garbagego.app.ui.components.NeedsOriginContent
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.ProblemContent
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.SectionTitle
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.StopRow
import com.garbagego.app.ui.map.GoMap
import com.garbagego.app.ui.map.OriginMarker
import com.garbagego.app.ui.map.StopDot
import com.garbagego.app.ui.map.StopMarker
import com.garbagego.app.ui.theme.GoType

@Composable
fun NearbyRoute(viewModel: NearbyViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    NearbyScreen(state, viewModel::onIntent)
}

@Composable
fun NearbyScreen(state: NearbyState, onIntent: (NearbyIntent) -> Unit) = Screen {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 22.dp),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        Heading("附近收運點", style = GoType.Title)
        AreaButton(state.area) { onIntent(NearbyIntent.ChangeOrigin) }
    }
    Box(Modifier.weight(1f)) {
        when (val content = state.content) {
            NearbyContent.Loading -> LoadingContent()
            NearbyContent.NeedsOrigin -> NeedsOriginContent { onIntent(NearbyIntent.ChangeOrigin) }
            is NearbyContent.Failed -> ErrorContent(content.error, { onIntent(NearbyIntent.Retry) })
            NearbyContent.OutOfService -> ProblemContent(
                R.drawable.ic_place,
                "不在服務範圍",
                "這個位置 2 公里內沒有收運點。目前只提供臺中市的清運資料。",
            ) { PrimaryButton("換個出發地點", R.drawable.ic_place, { onIntent(NearbyIntent.ChangeOrigin) }) }

            is NearbyContent.Ready -> ReadyContent(content, onIntent)
        }
    }
    BottomBar(Tab.Map) { onIntent(NearbyIntent.SelectTab(it)) }
}

@Composable
private fun ReadyContent(content: NearbyContent.Ready, onIntent: (NearbyIntent) -> Unit) {
    val points = remember(content) { listOf(content.origin) + content.stops.map { it.position } }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
        item {
            GoMap(fit = points) {
                OriginMarker(content.origin)
                // 市區最多有 50 站，全部標站號會疊在一起，所以只標推薦和備選。首選最後畫，才不會被蓋住。
                for (stop in content.stops.sortedByDescending { it.role }) {
                    val title = "${stop.number}，${stop.title}"
                    val open = { onIntent(NearbyIntent.OpenStop(stop.id)) }
                    if (stop.role == StopRole.Other) {
                        StopDot(stop.position, title, open)
                    } else {
                        StopMarker(stop.position, stop.number, title, stop.role == StopRole.Primary, open)
                    }
                }
            }
        }
        item {
            Column(Modifier.padding(start = 24.dp, top = 5.dp, end = 24.dp)) {
                SectionTitle(nearbyCountText(content.stops.size, "個收運點"))
                SmallText("${nearbyRangeText(content.stops.size)}　·　由近到遠", Modifier.padding(bottom = 8.dp))
                Line()
                if (content.stops.isEmpty()) {
                    SmallText("500 公尺內沒有收運點，換個出發地點再試試。", Modifier.padding(vertical = 16.dp))
                }
            }
        }
        items(content.stops, key = { it.id }) { stop ->
            Column(Modifier.padding(horizontal = 24.dp)) {
                StopRow(stop.number, stop.title, stop.meta) { onIntent(NearbyIntent.OpenStop(stop.id)) }
                Line()
            }
        }
    }
}

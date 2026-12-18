package com.garbagego.app.feature.walk

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.data.Origin
import com.garbagego.app.domain.areaText
import com.garbagego.app.domain.shortAddress
import com.garbagego.app.feature.stop.StopRole
import com.garbagego.app.ui.components.Badge
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.ErrorContent
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.IconText
import com.garbagego.app.ui.components.KeyValueRow
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.LoadingContent
import com.garbagego.app.ui.components.NeedsOriginContent
import com.garbagego.app.ui.components.Notice
import com.garbagego.app.ui.components.NumberText
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.map.GoMap
import com.garbagego.app.ui.map.OriginMarker
import com.garbagego.app.ui.map.StopMarker
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun WalkRoute(viewModel: WalkViewModel, navigate: (Nav) -> Unit) {
    val content by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    WalkScreen(content, viewModel::onIntent)
}

@Composable
fun WalkScreen(content: WalkContent, onIntent: (WalkIntent) -> Unit) = Screen {
    val isFallback = content is WalkContent.Ready && content.path == null
    ScreenHeader(if (isFallback) "步行資訊" else "步行路線", { onIntent(WalkIntent.Back) })
    when (content) {
        WalkContent.Loading -> LoadingContent(text = "正在找步行路線…")
        WalkContent.NeedsOrigin -> NeedsOriginContent { onIntent(WalkIntent.ChooseOrigin) }
        is WalkContent.Failed -> ErrorContent(content.error, { onIntent(WalkIntent.Retry) }) {
            SecondaryButton("查看其他附近站點", R.drawable.ic_map, { onIntent(WalkIntent.OpenNearby) })
        }

        is WalkContent.Ready ->
            if (content.path == null) FallbackContent(content, onIntent) else RouteContent(content, content.path, onIntent)
    }
}

@Composable
private fun RouteContent(content: WalkContent.Ready, path: List<Origin>, onIntent: (WalkIntent) -> Unit) {
    val stop = content.stop
    val position = Origin(stop.lat, stop.lon)
    val points = remember(content) { path + content.origin + position }
    GoMap(fit = points, path = path) {
        OriginMarker(content.origin)
        StopMarker(position, content.number, "${stop.shortAddress}，查看站點", content.role != StopRole.Alternative) {
            onIntent(WalkIntent.OpenStop)
        }
    }
    ScrollContent(top = 18.dp, gap = 10.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
            when (content.role) {
                StopRole.Primary -> Badge("推薦站點", Tone.Mint)
                StopRole.Alternative -> Badge("備選站點", Tone.Gold)
                StopRole.Other -> Badge("附近站點", Tone.Pale)
            }
            SmallText(areaText(stop.area))
        }
        Heading(stop.shortAddress, style = GoType.Title)
        Row(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(14.dp))
                .background(GoColor.Pale)
                .padding(horizontal = 16.dp, vertical = 13.dp),
            Arrangement.spacedBy(46.dp),
        ) {
            Metric("步行時間", "約 ${content.minutes} 分鐘")
            Metric("路線長度", content.distance)
        }
        val eta = content.eta
        IconText(R.drawable.ic_schedule, listOfNotNull(eta.shortLabel, eta.time).joinToString(" "))
        SmallText(eta.gps ?: eta.notice.orEmpty())
        PrimaryButton("查看站點與每週時段", R.drawable.ic_calendar, { onIntent(WalkIntent.OpenStop) })
    }
}

@Composable
private fun Metric(label: String, value: String) {
    Column {
        SmallText(label)
        NumberText(value, GoType.Time)
    }
}

/** 設計稿 21：只有直線粗估時不畫路線，免得看起來像真的路。 */
@Composable
private fun FallbackContent(content: WalkContent.Ready, onIntent: (WalkIntent) -> Unit) {
    val stop = content.stop
    ScrollContent(top = 23.dp, gap = 13.dp) {
        TitleBlock("${areaText(stop.area)}${stop.village}", stop.shortAddress)
        Surface(
            Modifier.fillMaxWidth(),
            RoundedCornerShape(15.dp),
            GoColor.White,
            border = BorderStroke(1.dp, GoColor.Line),
        ) {
            Column(Modifier.padding(17.dp), Arrangement.spacedBy(10.dp)) {
                Badge("直線粗估", Tone.Gold, icon = R.drawable.ic_info)
                Heading("步行路線暫時無法取得", style = GoType.Sub)
                Text(
                    "目前只能依兩點的直線距離粗估。街廓、路口與可通行路段都可能增加步行時間。",
                    style = GoType.Body,
                    color = GoColor.Muted,
                )
            }
        }
        KeyValueRow("步行粗估", "約 ${content.minutes} 分鐘")
        Line()
        Notice("無法確認可通行的路徑，這裡暫停顯示路線。")
        PrimaryButton("查看其他附近站點", R.drawable.ic_map, { onIntent(WalkIntent.OpenNearby) })
        SecondaryButton("查看站點與每週時段", R.drawable.ic_calendar, { onIntent(WalkIntent.OpenStop) })
    }
}

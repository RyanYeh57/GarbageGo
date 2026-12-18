package com.garbagego.app.feature.stop

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.data.api.GeocodeLevel
import com.garbagego.app.domain.EtaTone
import com.garbagego.app.domain.areaText
import com.garbagego.app.domain.shortAddress
import com.garbagego.app.ui.components.Badge
import com.garbagego.app.ui.components.CircleButton
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.ErrorContent
import com.garbagego.app.ui.components.KeyValueRow
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.LoadingContent
import com.garbagego.app.ui.components.Notice
import com.garbagego.app.ui.components.NumberText
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SectionTitle
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun StopRoute(viewModel: StopViewModel, navigate: (Nav) -> Unit) {
    val content by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    StopScreen(content, viewModel::onIntent)
}

@Composable
fun StopScreen(content: StopContent, onIntent: (StopIntent) -> Unit) = Screen {
    ScreenHeader("收運點詳情", { onIntent(StopIntent.Back) }) {
        CircleButton(R.drawable.ic_info, "資料說明", { onIntent(StopIntent.OpenDataInfo) })
    }
    when (content) {
        StopContent.Loading -> LoadingContent()
        is StopContent.Failed -> ErrorContent(content.error, { onIntent(StopIntent.Retry) }) {
            SecondaryButton("查看附近站點", R.drawable.ic_map, { onIntent(StopIntent.OpenNearby) })
        }

        is StopContent.Ready -> ReadyContent(content, onIntent)
    }
}

@Composable
private fun ReadyContent(content: StopContent.Ready, onIntent: (StopIntent) -> Unit) {
    val stop = content.stop
    val caption = listOfNotNull(
        areaText(stop.area) + stop.village,
        when (content.role) {
            StopRole.Primary -> "推薦收運點"
            StopRole.Alternative -> "備選收運點"
            StopRole.Other -> null
        },
        "位置是大概的".takeIf { stop.geocodeLevel == GeocodeLevel.ApproxNearbyNumber },
    ).joinToString("　·　")

    ScrollContent(top = 16.dp, gap = 12.dp) {
        TitleBlock(caption, stop.shortAddress, gap = 12.dp)
        TimeCard(content)
        content.eta.notice?.let { Notice(it) }
        content.today?.let { SmallText("今日表定 $it") }
        WeeklyTable(content)
        if (content.eta.tone == EtaTone.Live || content.eta.badge == "僅有表定") {
            PrimaryButton("查看步行路線", R.drawable.ic_walk, { onIntent(StopIntent.OpenWalk) })
        } else {
            PrimaryButton("查看其他附近站點", R.drawable.ic_map, { onIntent(StopIntent.OpenNearby) })
            if (content.canWalk) {
                SecondaryButton("查看步行路線", R.drawable.ic_walk, { onIntent(StopIntent.OpenWalk) })
            }
        }
    }
}

/** 推估時間用深底，表定時段用淺底：一眼分得出是不是預估。 */
@Composable
private fun TimeCard(content: StopContent.Ready) {
    val eta = content.eta
    val dark = eta.isEstimate
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(if (dark) GoColor.Dark else GoColor.Pale)
            .padding(horizontal = 17.dp, vertical = 15.dp),
        Arrangement.spacedBy(5.dp),
    ) {
        when (eta.tone) {
            EtaTone.Live -> Badge(eta.badge, Tone.Mint)
            EtaTone.History -> Badge(eta.badge, Tone.Pale, icon = R.drawable.ic_schedule)
            EtaTone.Caution -> Badge(eta.badge, Tone.Gold)
            EtaTone.Gone -> Badge(eta.badge, Tone.Gold)
        }
        if (eta.time != null) {
            Text(eta.label, style = GoType.Medium, color = if (dark) GoColor.Air else GoColor.Muted)
            NumberText(eta.time, GoType.Time, if (dark) GoColor.White else GoColor.Ink)
        }
        val source = eta.source ?: "一般垃圾".takeIf { eta.time != null }
        source?.let { SmallText(it, color = if (dark) GoColor.White else GoColor.Muted) }
    }
}

@Composable
private fun WeeklyTable(content: StopContent.Ready) {
    Column {
        SectionTitle("每週收運時段")
        Line()
        if (content.weekly.rows.isEmpty()) {
            SmallText("這一站沒有班表資料。", Modifier.padding(vertical = 12.dp))
        }
        content.weekly.rows.forEachIndexed { index, row ->
            if (index > 0) Line()
            KeyValueRow(row.days, row.text)
        }
        content.weekly.footnote?.let { SmallText(it, Modifier.padding(top = 2.dp)) }
        SmallText("清運車號 ${content.stop.carLicence.ifBlank { "未提供" }}", Modifier.padding(top = 2.dp))
    }
}

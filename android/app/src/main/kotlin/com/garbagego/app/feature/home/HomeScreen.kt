package com.garbagego.app.feature.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Tab
import com.garbagego.app.data.api.RecommendationItem
import com.garbagego.app.data.api.Risk
import com.garbagego.app.domain.areaText
import com.garbagego.app.domain.clock
import com.garbagego.app.domain.dateText
import com.garbagego.app.domain.nearbyCountText
import com.garbagego.app.domain.rowText
import com.garbagego.app.domain.shortAddress
import com.garbagego.app.domain.slackText
import com.garbagego.app.domain.toDisplay
import com.garbagego.app.domain.walkMinutes
import com.garbagego.app.ui.components.AreaButton
import com.garbagego.app.ui.components.Badge
import com.garbagego.app.ui.components.BottomBar
import com.garbagego.app.ui.components.BrandHeader
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.ErrorContent
import com.garbagego.app.ui.components.GoIcon
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.IconText
import com.garbagego.app.ui.components.IconTile
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.LoadingContent
import com.garbagego.app.ui.components.NeedsOriginContent
import com.garbagego.app.ui.components.NumberText
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SectionTitle
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.StopRow
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType
import java.time.format.DateTimeFormatter

@Composable
fun HomeRoute(viewModel: HomeViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    LifecycleResumeEffect(viewModel) {
        viewModel.onIntent(HomeIntent.Resumed)
        onPauseOrDispose {}
    }
    HomeScreen(state, viewModel::onIntent)
}

@Composable
fun HomeScreen(state: HomeState, onIntent: (HomeIntent) -> Unit) = Screen {
    BrandHeader { AreaButton(state.area) { onIntent(HomeIntent.ChangeOrigin) } }
    Box(Modifier.weight(1f)) {
        when (val content = state.content) {
            HomeContent.Loading -> LoadingContent(text = "正在比對附近站點和車輛…")
            HomeContent.NeedsOrigin -> NeedsOriginContent { onIntent(HomeIntent.ChangeOrigin) }
            is HomeContent.Failed -> ErrorContent(content.error, { onIntent(HomeIntent.Refresh) }) {
                SecondaryButton("檢查連線設定", R.drawable.ic_settings, { onIntent(HomeIntent.OpenSettings) })
            }

            is HomeContent.Nothing -> Refreshable(state, onIntent) { NothingContent(state, content, onIntent) }
            is HomeContent.Recommended -> Refreshable(state, onIntent) { RecommendedContent(state, content, onIntent) }
        }
    }
    // 設計稿 20：查詢失敗時沒有底部導覽，其他分頁一樣連不上。
    if (state.content !is HomeContent.Failed) BottomBar(Tab.Recommend) { onIntent(HomeIntent.SelectTab(it)) }
}

@Composable
private fun Refreshable(state: HomeState, onIntent: (HomeIntent) -> Unit, content: @Composable () -> Unit) {
    PullToRefreshBox(state.refreshing, { onIntent(HomeIntent.Refresh) }) { content() }
}

@Composable
private fun SimulatedBadge(state: HomeState) {
    val time = state.simulatedAt ?: return
    Badge("模擬時間 ${time.format(DateTimeFormatter.ofPattern("M/d HH:mm"))}", Tone.Gold, icon = R.drawable.ic_schedule)
}

@Composable
private fun RecommendedContent(
    state: HomeState,
    content: HomeContent.Recommended,
    onIntent: (HomeIntent) -> Unit,
) {
    val primary = content.primary
    ScrollContent(top = 15.dp, gap = 11.dp) {
        TitleBlock("${dateText(state.date)}　／　${areaText(primary.stop.area)}", "現在去哪倒垃圾？")
        SimulatedBadge(state)
        PrimaryCard(primary) { onIntent(HomeIntent.OpenStop(primary.stop.id)) }
        IconText(R.drawable.ic_schedule, slackText(primary.slackS) ?: primary.reason, 18.dp, GoColor.Teal)
        val eta = primary.eta.toDisplay()
        SmallText(listOfNotNull(eta.gps, "${clock(content.queriedAt)} 查詢").joinToString("　·　"))
        RiskBadges(primary.risks)
        PrimaryButton("查看步行路線", R.drawable.ic_walk, { onIntent(HomeIntent.OpenWalk(primary.stop.id)) })
        Column(Modifier.padding(top = 3.dp)) {
            SectionTitle("其他選擇") {
                val count = content.nearbyCount ?: return@SectionTitle
                Row(
                    Modifier
                        .clip(RoundedCornerShape(22.dp))
                        .clickable(role = Role.Button) { onIntent(HomeIntent.SelectTab(Tab.Map)) }
                        .heightIn(min = 44.dp)
                        .padding(start = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(nearbyCountText(count, "站"), style = GoType.Medium, color = GoColor.Teal)
                    GoIcon(R.drawable.ic_chevron_right, 18.dp, GoColor.Teal)
                }
            }
            Line()
            if (content.alternatives.isEmpty()) {
                SmallText("附近沒有其他來得及的站點。", Modifier.padding(vertical = 14.dp))
            }
            for (item in content.alternatives) {
                StopRow(content.numberOf(item.stop.id), item.stop.shortAddress, item.eta.toDisplay().rowText()) {
                    onIntent(HomeIntent.OpenStop(item.stop.id))
                }
            }
        }
    }
}

/** ETA 的來源已經寫在 GPS 那一行，這裡只標位置和步行時間的風險。 */
@Composable
private fun RiskBadges(risks: List<Risk>) {
    val labels = risks.mapNotNull {
        when (it) {
            Risk.ApproxLocation -> "位置是大概的"
            Risk.WalkFallback -> "步行時間是粗估"
            else -> null
        }
    }
    if (labels.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        labels.forEach { Badge(it, Tone.Gold) }
    }
}

@Composable
private fun PrimaryCard(item: RecommendationItem, onClick: () -> Unit) {
    val address = item.stop.shortAddress
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    // 設計稿的地址很短，和插畫並排。真實地址放不下時，插畫往下移，地址用整行。
    val besideTruck = remember(address, density) {
        with(density) { measurer.measure(address, GoType.Title).size.width.toDp() } <= 136.dp
    }
    Surface(onClick, Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp), color = GoColor.Dark) {
        Box {
            Image(
                painterResource(R.drawable.ill_truck),
                null,
                Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = if (besideTruck) 26.dp else 58.dp, end = 8.dp)
                    .size(176.dp, 126.dp),
            )
            Box(
                Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = 8.dp, end = 11.dp)
                    .size(28.dp)
                    .background(GoColor.Muted, CircleShape),
                contentAlignment = Alignment.Center,
            ) { GoIcon(R.drawable.ic_chevron_right, 18.dp, GoColor.White) }
            Column(Modifier.padding(start = 18.dp, top = 15.dp, end = 18.dp, bottom = 11.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(7.dp).background(GoColor.Sun, CircleShape))
                    Text("建議前往", style = GoType.Tag, color = GoColor.Sun)
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    address,
                    style = GoType.Title,
                    color = GoColor.White,
                    autoSize = TextAutoSize.StepBased(minFontSize = 16.sp, maxFontSize = 25.sp),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(if (besideTruck) 10.dp else 42.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalAlignment = Alignment.Bottom) {
                    NumberText(walkMinutes(item.walk.durationS).toString(), GoType.Num, GoColor.Sun)
                    Text("分鐘步行", Modifier.padding(bottom = 5.dp), style = GoType.Medium, color = GoColor.White)
                }
                Spacer(Modifier.height(14.dp))
                Line(color = GoColor.Muted)
                Spacer(Modifier.height(8.dp))
                val eta = item.eta.toDisplay()
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    SmallText(eta.shortLabel, color = GoColor.White)
                    NumberText(eta.time ?: "—", GoType.Time, GoColor.White)
                }
            }
        }
    }
}

@Composable
private fun NothingContent(state: HomeState, content: HomeContent.Nothing, onIntent: (HomeIntent) -> Unit) {
    val outOfService = state.area?.endsWith("區") != true
    ScrollContent(top = 20.dp, gap = 15.dp) {
        val place = if (outOfService) "不在服務範圍" else areaText(state.area.orEmpty())
        TitleBlock("$place　／　查詢結果", "附近還有機會嗎？")
        SimulatedBadge(state)
        Surface(
            Modifier.fillMaxWidth(),
            RoundedCornerShape(16.dp),
            GoColor.White,
            border = BorderStroke(1.dp, GoColor.Line),
        ) {
            Column(Modifier.padding(horizontal = 18.dp, vertical = 17.dp), Arrangement.spacedBy(10.dp)) {
                IconTile(R.drawable.ic_schedule, 46.dp, 14.dp, 26.dp, GoColor.Gold, GoColor.Amber)
                Heading("暫時沒有合適的站點", style = GoType.Title)
                Text(content.message, style = GoType.Body, color = GoColor.Muted)
            }
        }
        if (!outOfService) {
            PrimaryButton("查看附近站點與班表", R.drawable.ic_calendar, { onIntent(HomeIntent.SelectTab(Tab.Map)) })
        }
        SecondaryButton("換個出發地點", R.drawable.ic_place, { onIntent(HomeIntent.ChangeOrigin) })
    }
}

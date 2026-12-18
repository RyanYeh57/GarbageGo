package com.garbagego.app.feature.origin

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.BiasAlignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.ui.components.CircleButton
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.GoIcon
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.IconText
import com.garbagego.app.ui.components.IconTile
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.Notice
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.map.GoMap
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun OriginRoute(viewModel: OriginViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    OriginEffects(viewModel, navigate)
    OriginScreen(state, viewModel::onIntent)
}

@Composable
fun PermissionRoute(viewModel: OriginViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    OriginEffects(viewModel, navigate)
    PermissionScreen(state, viewModel::onIntent)
}

@Composable
private fun OriginEffects(viewModel: OriginViewModel, navigate: (Nav) -> Unit) {
    val launcher = rememberLauncherForActivityResult(RequestMultiplePermissions()) { result ->
        viewModel.onIntent(OriginIntent.PermissionResult(result.values.any { it }))
    }
    CollectEffects(viewModel.effects) { effect ->
        when (effect) {
            is OriginEffect.Navigate -> navigate(effect.nav)
            OriginEffect.RequestPermission -> launcher.launch(
                arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION),
            )
        }
    }
}

@Composable
fun OriginScreen(state: OriginState, onIntent: (OriginIntent) -> Unit) = Screen {
    ScreenHeader("出發位置", { onIntent(OriginIntent.Back) }) {
        CircleButton(R.drawable.ic_settings, "連線設定", { onIntent(OriginIntent.OpenSettings) })
    }
    ScrollContent(top = 22.dp, gap = 16.dp) {
        TitleBlock("臺中市清運查詢", "你從哪裡出發？")
        Text("用出發位置估算步行時間，才能找出比較有機會趕上的收運點。", style = GoType.Body)
        MapPreview()
        state.message?.let { Notice(it) }
        PrimaryButton(
            if (state.locating) "正在定位…" else "使用目前位置",
            R.drawable.ic_my_location,
            { onIntent(OriginIntent.UseCurrentLocation) },
            loading = state.locating,
        )
        SecondaryButton("在地圖上選位置", R.drawable.ic_map, { onIntent(OriginIntent.PickOnMap) })
        Line()
        IconText(
            R.drawable.ic_info,
            "僅在查詢附近收運點時使用位置，不會儲存。",
            iconTint = GoColor.Muted,
            style = GoType.Small,
            color = GoColor.Muted,
        )
    }
}

/** 裝飾用的街廓圖，不是真的地圖。 */
@Composable
private fun MapPreview() {
    Box(
        Modifier.fillMaxWidth().height(163.dp).clip(RoundedCornerShape(16.dp)),
        contentAlignment = Alignment.Center,
    ) {
        Image(
            painterResource(R.drawable.ill_map),
            null,
            Modifier.matchParentSize(),
            alignment = BiasAlignment(0f, -0.22f),
            contentScale = ContentScale.Crop,
        )
        Row(
            Modifier
                .clip(RoundedCornerShape(22.dp))
                .background(GoColor.Ink)
                .padding(horizontal = 12.dp, vertical = 8.dp),
            Arrangement.spacedBy(6.dp),
            Alignment.CenterVertically,
        ) {
            GoIcon(R.drawable.ic_my_location, 21.dp, GoColor.Sun)
            Text("出發位置", style = GoType.Medium, color = GoColor.White)
        }
    }
}

@Composable
fun PermissionScreen(state: OriginState, onIntent: (OriginIntent) -> Unit) = Screen {
    ScreenHeader("定位授權", { onIntent(OriginIntent.Back) })
    ScrollContent(top = 46.dp, gap = 18.dp) {
        IconTile(R.drawable.ic_my_location, 60.dp, 20.dp, 32.dp, GoColor.Mint, GoColor.Teal)
        Heading("允許使用位置？")
        Text("GarbageGo 會依目前位置估算到站步行時間。你也可以自行在地圖上選出發點。", style = GoType.Body)
        state.message?.let { Notice(it) }
        PrimaryButton(
            if (state.locating) "正在定位…" else "使用 App 期間允許",
            R.drawable.ic_check,
            { onIntent(OriginIntent.AllowLocation) },
            loading = state.locating,
        )
        SecondaryButton("略過，手動選點", R.drawable.ic_map, { onIntent(OriginIntent.PickOnMap) })
    }
}

@Composable
fun PickOnMapRoute(viewModel: PickOnMapViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    PickOnMapScreen(state, viewModel::onIntent)
}

@Composable
fun PickOnMapScreen(state: PickState, onIntent: (PickIntent) -> Unit) = Screen {
    ScreenHeader("在地圖上選位置", { onIntent(PickIntent.Back) })
    val start = remember { listOf(state.center) } // 之後由使用者拖動，不再被 state 拉回去
    GoMap(
        fit = start,
        onCenterChanged = { onIntent(PickIntent.MapMoved(it)) },
        foreground = {
            // 圖釘尖端對準地圖中心。
            GoIcon(
                R.drawable.ic_place,
                40.dp,
                GoColor.Ink,
                Modifier.align(Alignment.Center).offset(y = (-17).dp),
                description = "出發點圖釘",
            )
        },
    )
    ScrollContent(top = 22.dp, gap = 13.dp) {
        Heading("選擇出發點")
        Text(
            when (val place = state.place) {
                PickPlace.Looking -> "查詢地點中…"
                is PickPlace.Found -> place.name
                PickPlace.OutOfService -> "不在服務範圍"
                PickPlace.Unknown -> "暫時查不到地名"
            },
            style = GoType.Bold,
        )
        Text(
            if (state.place == PickPlace.OutOfService) {
                "這裡 2 公里內沒有收運點。請把圖釘移到臺中市內。"
            } else {
                "移動地圖，以圖釘所在位置搜尋附近收運點。"
            },
            style = GoType.Body,
        )
        PrimaryButton("從這裡查詢", R.drawable.ic_my_location, { onIntent(PickIntent.Confirm) })
    }
}

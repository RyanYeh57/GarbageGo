package com.garbagego.app.ui.map

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.garbagego.app.R
import com.garbagego.app.data.Origin
import com.garbagego.app.ui.components.GoIcon
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType
import org.maplibre.compose.camera.CameraFit
import org.maplibre.compose.camera.CameraPosition
import org.maplibre.compose.expressions.dsl.const
import org.maplibre.compose.expressions.value.LineCap
import org.maplibre.compose.expressions.value.LineJoin
import org.maplibre.compose.interaction.MapInteractions
import org.maplibre.compose.layers.LineLayer
import org.maplibre.compose.map.CameraConstraints
import org.maplibre.compose.map.MaplibreMap
import org.maplibre.compose.map.rememberMapState
import org.maplibre.compose.overlay.MapOverlayScope
import org.maplibre.compose.sources.GeoJsonData
import org.maplibre.compose.sources.rememberGeoJsonSource
import org.maplibre.compose.style.BaseStyle
import org.maplibre.compose.util.DpPadding
import org.maplibre.spatialk.geojson.BoundingBox
import org.maplibre.spatialk.geojson.Position

/**
 * 國土測繪中心的臺灣通用電子地圖。只抓到 zoom 15：更高層級是否能直接使用還沒確認
 * （docs/architecture/p1-tech-selection.md D4），再放大就拿 15 級的圖放大。
 */
private val EMAP_STYLE = BaseStyle.Json(
    """
    {"version": 8,
     "sources": {"emap": {"type": "raster", "tileSize": 256, "maxzoom": 15,
       "tiles": ["https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/{z}/{y}/{x}"]}},
     "layers": [
       {"id": "background", "type": "background", "paint": {"background-color": "#E9EADF"}},
       {"id": "emap", "type": "raster", "source": "emap"}]}
    """.trimIndent(),
)

/** 平面地圖，不旋轉、不傾斜：站點標記和路線比較好認。 */
private val FLAT = MapInteractions {
    camera {
        rotate { enabled = false }
        pitch { enabled = false }
    }
}

private val CONSTRAINTS = CameraConstraints {
    minZoom = 9.0
    maxZoom = 17.0
}

/** 至少涵蓋約 330 公尺：點很近時不要一直放大，圖磚只到 15 級，會糊。 */
private const val MIN_HALF_SPAN = 0.0015

private fun boundsOf(points: List<Origin>): BoundingBox {
    val lats = points.map { it.lat }
    val lons = points.map { it.lon }
    val lat = (lats.min() + lats.max()) / 2
    val lon = (lons.min() + lons.max()) / 2
    val halfLat = maxOf((lats.max() - lats.min()) / 2, MIN_HALF_SPAN)
    val halfLon = maxOf((lons.max() - lons.min()) / 2, MIN_HALF_SPAN)
    return BoundingBox(west = lon - halfLon, south = lat - halfLat, east = lon + halfLon, north = lat + halfLat)
}

private fun Origin.toPosition() = Position(longitude = lon, latitude = lat)

@Composable
private fun mapHeight() = with(LocalDensity.current) {
    minOf(310.dp, LocalWindowInfo.current.containerSize.height.toDp() * 0.45f)
}

/**
 * @param fit 一開始要全部看得到的點
 * @param path 步行路線，沿街的點
 * @param onCenterChanged 使用者移動地圖後的中心點
 * @param overlay 疊在地圖上的標記，用 [MapOverlayScope.placedAt] 定位
 */
@Composable
fun GoMap(
    fit: List<Origin>,
    modifier: Modifier = Modifier,
    path: List<Origin>? = null,
    onCenterChanged: ((Origin) -> Unit)? = null,
    foreground: @Composable BoxScope.() -> Unit = {},
    overlay: @Composable MapOverlayScope.() -> Unit = {},
) {
    val state = rememberMapState(
        baseStyle = EMAP_STYLE,
        initialCameraPosition = CameraPosition(center = fit.first().toPosition(), zoom = 14.5),
    ) {
        if (path != null) RouteLayers(path)
    }
    LaunchedEffect(state, fit) {
        if (fit.size > 1) {
            state.fitCameraToBounds(
                boundsOf(fit),
                CameraFit(fitPadding = DpPadding(48.dp, 48.dp, 48.dp, 48.dp)),
            )
        }
    }
    if (onCenterChanged != null) {
        val currentOnCenterChanged by rememberUpdatedState(onCenterChanged)
        LaunchedEffect(state) {
            snapshotFlow { state.cameraPosition.center to state.isCameraMoving }.collect { (center, moving) ->
                if (!moving) currentOnCenterChanged(Origin(center.latitude, center.longitude))
            }
        }
    }
    Box(modifier.fillMaxWidth().height(mapHeight()).clipToBounds()) {
        MaplibreMap(
            state = state,
            cameraConstraints = CONSTRAINTS,
            interactions = FLAT,
            overlay = overlay,
        )
        foreground()
        MapCredit(if (path == null) EMAP_CREDIT else "$EMAP_CREDIT　© OpenStreetMap contributors")
    }
}

private const val EMAP_CREDIT = "© 內政部國土測繪中心"

@Composable
private fun RouteLayers(path: List<Origin>) {
    val line = remember(path) {
        val points = path.joinToString(",") { "[${it.lon},${it.lat}]" }
        GeoJsonData.JsonString(
            """{"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":[$points]}}""",
        )
    }
    val source = rememberGeoJsonSource(line)
    LineLayer(
        id = "route-casing",
        source = source,
        color = const(Color.White),
        width = const(9.dp),
        cap = const(LineCap.Round),
        join = const(LineJoin.Round),
    )
    LineLayer(
        id = "route",
        source = source,
        color = const(GoColor.Teal),
        width = const(4.5.dp),
        dasharray = const(listOf(0.1f, 1.8f)),
        cap = const(LineCap.Round),
        join = const(LineJoin.Round),
    )
}

@Composable
private fun BoxScope.MapCredit(text: String) {
    Text(
        text,
        Modifier
            .align(Alignment.BottomStart)
            .padding(12.dp)
            .clip(RoundedCornerShape(6.dp))
            .background(GoColor.Paper)
            .padding(horizontal = 8.dp, vertical = 3.dp),
        style = GoType.Tag,
        color = GoColor.Muted,
    )
}

/** 站點標記：首選深底白字，其他白底。點擊範圍 44dp。 */
@Composable
fun MapOverlayScope.StopMarker(
    position: Origin,
    number: String?,
    title: String,
    filled: Boolean,
    onClick: (() -> Unit)? = null,
) {
    val foreground = if (filled) GoColor.White else GoColor.Ink
    val click = if (onClick == null) Modifier.semantics { contentDescription = title } else Modifier.markerButton(title, onClick)
    Box(
        Modifier.placedAt(position.toPosition()).size(44.dp).then(click),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier
                .size(32.dp)
                .clip(CircleShape)
                .background(if (filled) GoColor.Ink else GoColor.White)
                .border(2.dp, GoColor.Teal, CircleShape)
                .clearAndSetSemantics {},
            contentAlignment = Alignment.Center,
        ) {
            if (number == null) {
                GoIcon(R.drawable.ic_truck, 16.dp, foreground)
            } else {
                Text(number, style = GoType.En, color = foreground)
            }
        }
    }
}

/** 不是推薦也不是備選的站。點擊範圍只有 24dp：站點很密，再大會點到隔壁站。 */
@Composable
fun MapOverlayScope.StopDot(position: Origin, title: String, onClick: () -> Unit) {
    Box(
        Modifier.placedAt(position.toPosition()).size(24.dp).markerButton(title, onClick),
        contentAlignment = Alignment.Center,
    ) {
        Box(Modifier.size(12.dp).background(GoColor.White, CircleShape).border(3.dp, GoColor.Teal, CircleShape))
    }
}

private fun Modifier.markerButton(title: String, onClick: () -> Unit) = this
    .clickable(interactionSource = null, indication = null, onClick = onClick)
    .semantics {
        contentDescription = title
        role = Role.Button
    }

@Composable
fun MapOverlayScope.OriginMarker(position: Origin) {
    Box(
        Modifier.placedAt(position.toPosition()).size(34.dp).semantics { contentDescription = "出發位置" },
        contentAlignment = Alignment.Center,
    ) {
        Box(Modifier.size(34.dp).background(GoColor.Teal.copy(alpha = 0.18f), CircleShape))
        Box(Modifier.size(20.dp).background(GoColor.White, CircleShape))
        Box(Modifier.size(13.dp).background(GoColor.Teal, CircleShape))
    }
}

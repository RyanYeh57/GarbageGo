package com.garbagego.app.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun GoIcon(@DrawableRes id: Int, size: Dp, tint: Color, modifier: Modifier = Modifier, description: String? = null) {
    Icon(painterResource(id), description, modifier.size(size), tint)
}

@Composable
fun PrimaryButton(
    text: String,
    @DrawableRes icon: Int,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    loading: Boolean = false,
) = WideButton(text, icon, onClick, modifier, GoColor.Dark, GoColor.White, null, loading)

@Composable
fun SecondaryButton(text: String, @DrawableRes icon: Int, onClick: () -> Unit, modifier: Modifier = Modifier) =
    WideButton(text, icon, onClick, modifier, GoColor.White, GoColor.Ink, BorderStroke(1.dp, GoColor.Line), false)

@Composable
private fun WideButton(
    text: String,
    @DrawableRes icon: Int,
    onClick: () -> Unit,
    modifier: Modifier,
    background: Color,
    foreground: Color,
    border: BorderStroke?,
    loading: Boolean,
) {
    Surface(
        onClick = onClick,
        modifier = modifier.fillMaxWidth().semantics { role = Role.Button },
        enabled = !loading,
        shape = RoundedCornerShape(14.dp),
        color = background,
        border = border,
    ) {
        Row(
            Modifier.heightIn(min = 52.dp).padding(horizontal = 18.dp, vertical = 8.dp),
            Arrangement.SpaceBetween,
            Alignment.CenterVertically,
        ) {
            Text(text, Modifier.weight(1f, fill = false), style = GoType.Bold, color = foreground)
            if (loading) {
                CircularProgressIndicator(Modifier.size(22.dp), foreground, 2.dp)
            } else {
                GoIcon(icon, 22.dp, foreground)
            }
        }
    }
}

/** 44dp 的圓形圖示按鈕。 */
@Composable
fun CircleButton(@DrawableRes icon: Int, description: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Surface(
        onClick = onClick,
        modifier = modifier.size(44.dp).semantics { role = Role.Button },
        shape = CircleShape,
        color = GoColor.Pale,
    ) {
        Box(contentAlignment = Alignment.Center) { GoIcon(icon, 21.dp, GoColor.Ink, description = description) }
    }
}

package com.garbagego.app

import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.garbagego.app.navigation.GarbageGoNavHost
import com.garbagego.app.ui.theme.GarbageGoTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val lightBar = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
        enableEdgeToEdge(statusBarStyle = lightBar, navigationBarStyle = lightBar)
        val container = (application as GarbageGoApp).container
        setContent { GarbageGoTheme { GarbageGoNavHost(container) } }
    }
}

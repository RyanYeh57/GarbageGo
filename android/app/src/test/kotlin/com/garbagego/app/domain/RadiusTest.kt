package com.garbagego.app.domain

import org.junit.Assert.assertEquals
import org.junit.Test

class RadiusTest {

    @Test
    fun `a complete list says how many stops are around`() {
        assertEquals("附近 3 站", nearbyCountText(3, "站"))
        assertEquals("搜尋範圍 500 公尺", nearbyRangeText(3))
        assertEquals("附近 49 站", nearbyCountText(49, "站"))
    }

    @Test
    fun `a list cut off by the API limit does not claim to be everything`() {
        assertEquals("最近 50 個收運點", nearbyCountText(50, "個收運點"))
        assertEquals("只列出最近的站", nearbyRangeText(50))
    }
}

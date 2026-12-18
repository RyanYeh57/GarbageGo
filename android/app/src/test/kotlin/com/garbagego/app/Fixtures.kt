package com.garbagego.app

import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.EtaStatus
import com.garbagego.app.data.api.GeocodeLevel
import com.garbagego.app.data.api.RecommendationItem
import com.garbagego.app.data.api.RecommendationResponse
import com.garbagego.app.data.api.Risk
import com.garbagego.app.data.api.ScheduleSlot
import com.garbagego.app.data.api.StopCandidate
import com.garbagego.app.data.api.StopDetail
import com.garbagego.app.data.api.WalkEstimate
import com.garbagego.app.data.api.WalkMethod
import com.garbagego.app.data.api.WalkRoute
import com.garbagego.app.data.api.WasteKind
import com.garbagego.app.data.api.WeeklySlot
import java.time.LocalTime
import java.time.OffsetDateTime

/** 2026-11-23 是星期一。 */
fun at(time: String): OffsetDateTime = OffsetDateTime.parse("2026-11-23T$time:00+08:00")

fun slot(kind: WasteKind, start: String, end: String) = ScheduleSlot(kind, LocalTime.parse(start), LocalTime.parse(end))

fun stop(id: Long, distanceM: Int = 75, address: String = "臺中市西區示範路${id}號") = StopCandidate(
    id = id,
    area = "西區",
    village = "示範里",
    address = address,
    lat = 24.1481,
    lon = 120.6742,
    geocodeLevel = GeocodeLevel.Exact,
    todaySlots = listOf(slot(WasteKind.General, "19:00", "19:10"), slot(WasteKind.Recycle, "19:00", "19:10")),
    distanceM = distanceM,
)

fun stopDetail(id: Long) = StopDetail(
    id = id,
    area = "西區",
    village = "示範里",
    address = "臺中市西區示範路${id}號",
    lat = 24.1481,
    lon = 120.6742,
    geocodeLevel = GeocodeLevel.Exact,
    carLicence = "TEST-0001",
    weekly = listOf(WeeklySlot(1, WasteKind.General, LocalTime.of(19, 0), LocalTime.of(19, 10))),
)

val liveEta = EtaEstimate(
    status = EtaStatus.Live,
    eta = at("19:04"),
    etaLow = at("19:01"),
    etaHigh = at("19:08"),
    dataTime = at("18:48"),
    scheduledStart = at("19:00"),
    scheduledEnd = at("19:10"),
    method = "delay_shift",
)

val scheduleEta = EtaEstimate(
    status = EtaStatus.ScheduleOnly,
    eta = at("19:45"),
    etaLow = at("19:31"),
    etaHigh = at("19:59"),
    scheduledStart = at("19:40"),
    scheduledEnd = at("19:50"),
    method = "schedule",
)

fun item(id: Long, eta: EtaEstimate = liveEta, slackS: Int? = 600, walkS: Int = 120) = RecommendationItem(
    stop = stop(id),
    walk = WalkEstimate(walkS, 75, WalkMethod.Valhalla),
    eta = eta,
    slackS = slackS,
    feasible = true,
    risks = emptyList<Risk>(),
    reason = "走路 2 分鐘，車子預計 19:04 到。",
)

fun recommendation(
    primary: RecommendationItem? = item(1),
    alternatives: List<RecommendationItem> = listOf(item(3, scheduleEta, walkS = 240)),
    message: String? = null,
) = RecommendationResponse(at("18:49"), primary, alternatives, message)

val walkRoute = WalkRoute(120, 75, WalkMethod.Valhalla, listOf(listOf(120.674, 24.148), listOf(120.6742, 24.1481)))

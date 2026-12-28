package com.byebyedima.mobile.ui.screens

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.AppUsage
import com.byebyedima.mobile.core.ChartPoint
import com.byebyedima.mobile.core.ScreenTimeReport
import com.byebyedima.mobile.core.ScreenTimeSummary
import com.byebyedima.mobile.core.formatCompactDuration
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GlassSurface
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.IconCircleButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import java.text.SimpleDateFormat
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.delay

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScreenTimeScreen(
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onMessage: (String) -> Unit,
    vm: ScreenTimeViewModel = viewModel(),
) {
    val state by vm.state.collectAsStateWithLifecycle()
    val connected = connState.status == ConnectionStatus.CONNECTED
    val lifecycleOwner = LocalLifecycleOwner.current

    var pickerTarget by remember { mutableStateOf<String?>(null) } // "from" | "to"
    var pendingFromMs by remember { mutableStateOf<Long?>(null) }

    LaunchedEffect(connected) {
        if (connected) {
            if (state.report == null) vm.load(state.period, state.customFromMs, state.customToMs)
            lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) {
                    delay(12_000)
                    vm.reload()
                }
            }
        }
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Gold, showMoon = false) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(
                title = "Экранное время",
                onBack = onBack,
                trailing = {
                    if (state.loading) {
                        Box(Modifier.size(42.dp), contentAlignment = Alignment.Center) {
                            CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.dp, modifier = Modifier.size(18.dp))
                        }
                    } else {
                        IconCircleButton(
                            icon = R.drawable.ic_refresh,
                            contentDescription = "Обновить",
                            onClick = {
                                if (!connected) return@IconCircleButton
                                if (state.period == "custom" && state.customFromMs != null) {
                                    vm.load("custom", state.customFromMs, state.customToMs)
                                } else {
                                    vm.load(state.period)
                                }
                            },
                            enabled = connected,
                        )
                    }
                },
            )
            Spacer(Modifier.height(8.dp))

            // ---- Period selector ------------------------------------------------
            Row(
                modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 18.dp),
                horizontalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                SCREEN_TIME_PERIODS.forEach { option ->
                    val selected = state.period == option.key
                    val shape = RoundedCornerShape(11.dp)
                    val interaction = remember { MutableInteractionSource() }
                    Box(
                        modifier = Modifier
                            .clip(shape)
                            .background(if (selected) BbdColors.Amber else Color(0xFF101927).copy(alpha = 0.72f))
                            .border(1.dp, if (selected) BbdColors.AmberHi.copy(alpha = 0.6f) else BbdColors.Line, shape)
                            .clickable(interactionSource = interaction, indication = null) {
                                if (option.key == "custom") {
                                    pendingFromMs = null
                                    pickerTarget = "from"
                                } else {
                                    vm.load(option.key)
                                }
                            }
                            .padding(horizontal = 13.dp, vertical = 8.dp),
                    ) {
                        Text(
                            text = option.shortLabel,
                            style = BbdTypography.labelMedium.copy(fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium),
                            color = if (selected) BbdColors.Ink0 else BbdColors.Muted,
                            maxLines = 1,
                        )
                    }
                }
            }
            Spacer(Modifier.height(10.dp))

            when {
                state.report == null && !connected -> {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(
                            icon = R.drawable.ic_chart,
                            title = "Нет связи с ПК",
                            subtitle = "Статистика хранится на компьютере.",
                            accent = BbdColors.Gold,
                        )
                        Spacer(Modifier.height(12.dp))
                        GradientButton(
                            text = "Подключить компьютер",
                            onClick = onOpenConnect,
                            gradient = BbdColors.GradScreenTime,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_wifi,
                        )
                    }
                }
                state.report == null && state.loading -> {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.5.dp, modifier = Modifier.size(28.dp))
                    }
                }
                state.report == null && state.error != null -> {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(icon = R.drawable.ic_error, title = "Нет данных", subtitle = state.error, accent = BbdColors.Coral)
                        Spacer(Modifier.height(12.dp))
                        GradientButton(
                            text = "Повторить",
                            onClick = { vm.load(state.period, state.customFromMs, state.customToMs) },
                            gradient = BbdColors.GradScreenTime,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_refresh,
                        )
                    }
                }
                else -> {
                    val report = state.report
                    if (report != null) {
                        Column(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth()
                                .verticalScroll(rememberScrollState())
                                .padding(horizontal = 20.dp),
                        ) {
                            if (!connected) {
                                InlineError("Нет связи с компьютером · показаны последние данные", modifier = Modifier.fillMaxWidth())
                                Spacer(Modifier.height(10.dp))
                            }
                            if (state.error != null) {
                                InlineError(state.error ?: "", modifier = Modifier.fillMaxWidth())
                                Spacer(Modifier.height(10.dp))
                            }
                            val periodLabel = when {
                                state.period == "custom" && state.customFromMs != null && state.customToMs != null ->
                                    "${formatDay(state.customFromMs ?: 0L)} – ${formatDay(state.customToMs ?: 0L)}"
                                else -> SCREEN_TIME_PERIODS.firstOrNull { it.key == state.period }?.label ?: "Сегодня"
                            }
                            Reveal(index = 0) { SummaryCard(report.summary, periodLabel) }
                            Spacer(Modifier.height(12.dp))

                            // ---- Main activity chart ----------------------------
                            Reveal(index = 1) {
                                SectionCard(title = "Активность", subtitle = "Активное время и простой по ${granularityLabel(report.charts.granularity)}") {
                                    if (report.charts.series.isEmpty()) {
                                        ChartEmpty()
                                    } else {
                                        ActivityBarsChart(report.charts.series)
                                        Spacer(Modifier.height(10.dp))
                                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                                            LegendDot(BbdColors.Amber, "Активно")
                                            LegendDot(Color(0xFF3E6282), "Простой")
                                        }
                                    }
                                }
                            }
                            Spacer(Modifier.height(12.dp))

                            // ---- Comparisons ------------------------------------
                            if (report.charts.weekly.isNotEmpty()) {
                                Reveal(index = 2) {
                                    ComparisonCard(title = "По неделям", subtitle = "8 недель", points = report.charts.weekly)
                                }
                                Spacer(Modifier.height(12.dp))
                            }
                            if (report.charts.monthly.isNotEmpty()) {
                                Reveal(index = 3) {
                                    ComparisonCard(title = "По месяцам", subtitle = "6 месяцев", points = report.charts.monthly)
                                }
                                Spacer(Modifier.height(12.dp))
                            }
                            if (report.charts.yearly.isNotEmpty()) {
                                Reveal(index = 4) {
                                    ComparisonCard(title = "По годам", subtitle = "5 лет", points = report.charts.yearly)
                                }
                                Spacer(Modifier.height(12.dp))
                            }

                            // ---- Apps --------------------------------------------
                            Reveal(index = 5) {
                                SectionCard(
                                    title = "Приложения",
                                    subtitle = if (report.apps.isEmpty()) "нет данных" else "по активному времени · ${report.apps.size}",
                                ) {
                                    if (report.apps.isEmpty()) {
                                        Column(
                                            modifier = Modifier.fillMaxWidth().padding(vertical = 14.dp),
                                            horizontalAlignment = Alignment.CenterHorizontally,
                                        ) {
                                            Icon(painterResource(R.drawable.ic_chart), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(26.dp))
                                            Spacer(Modifier.height(6.dp))
                                            Text("Запустите приложения на ПК.", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                                        }
                                    } else {
                                        report.apps.forEachIndexed { index, app ->
                                            if (index > 0) {
                                                Spacer(Modifier.height(13.dp))
                                                Box(Modifier.fillMaxWidth().height(1.dp).background(BbdColors.Line.copy(alpha = 0.45f)))
                                                Spacer(Modifier.height(13.dp))
                                            }
                                            AppUsageRow(rank = index + 1, app = app)
                                        }
                                    }
                                }
                            }
                            Spacer(Modifier.height(12.dp))
                            Text(
                                "Экран блокировки и простой (60 с) не учитываются",
                                style = BbdTypography.labelSmall,
                                color = BbdColors.Dim,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
                            )
                            Spacer(Modifier.height(18.dp))
                        }
                    }
                }
            }
        }
    }

    // ---- Custom period date pickers -------------------------------------------
    val target = pickerTarget
    if (target != null) {
        key(target) {
            val initial = if (target == "from") {
                pendingFromMs ?: state.customFromMs ?: System.currentTimeMillis()
            } else {
                pendingFromMs ?: System.currentTimeMillis()
            }
            val pickerState = rememberDatePickerState(initialSelectedDateMillis = initial)
            DatePickerDialog(
                onDismissRequest = { pickerTarget = null },
                confirmButton = {
                    TextButton(onClick = {
                        val selected = pickerState.selectedDateMillis
                        if (selected == null) {
                            onMessage("Выберите дату")
                        } else {
                            val dayStart = localStartOfDayMs(selected)
                            if (target == "from") {
                                pendingFromMs = dayStart
                                pickerTarget = "to"
                            } else {
                                val from = pendingFromMs ?: (dayStart - 6L * 86400000L)
                                if (dayStart < from) {
                                    onMessage("Дата окончания не может быть раньше даты начала")
                                } else if (from > System.currentTimeMillis()) {
                                    onMessage("Начало периода ещё не наступило")
                                    pickerTarget = null
                                } else {
                                    pickerTarget = null
                                    vm.load("custom", from, dayStart + 86400000L - 1000L)
                                }
                            }
                        }
                    }) {
                        Text(if (target == "from") "Далее" else "Показать", color = BbdColors.Amber)
                    }
                },
                dismissButton = {
                    TextButton(onClick = { pickerTarget = null }) {
                        Text("Отмена", color = BbdColors.Muted)
                    }
                },
            ) {
                DatePicker(state = pickerState, title = {
                    Text(
                        text = if (target == "from") "Начало периода" else "Конец периода",
                        modifier = Modifier.padding(start = 24.dp, top = 16.dp),
                        style = BbdTypography.titleMedium,
                        color = BbdColors.TextPrimary,
                    )
                })
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

@Composable
private fun SummaryCard(summary: ScreenTimeSummary, periodLabel: String) {
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(28.dp), accent = BbdColors.Gold) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(periodLabel, style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Amber, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = formatCompactDuration(summary.totalSeconds),
                        style = BbdTypography.displayMedium.copy(fontSize = 34.sp, lineHeight = 36.sp),
                        color = BbdColors.Ivory,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(2.dp))
                    Text(
                        text = if (summary.totalSeconds == 0L) "нет данных" else "за период",
                        style = BbdTypography.labelSmall,
                        color = BbdColors.Muted,
                    )
                }
                Spacer(Modifier.width(10.dp))
                SummaryRing(activeSeconds = summary.activeSeconds, idleSeconds = summary.idleSeconds, totalSeconds = summary.totalSeconds)
            }

            Spacer(Modifier.height(14.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(7.dp), modifier = Modifier.fillMaxWidth()) {
                MetricTile(label = "Активно", value = formatCompactDuration(summary.activeSeconds), accent = BbdColors.Amber, modifier = Modifier.weight(1f))
                MetricTile(label = "Простой", value = formatCompactDuration(summary.idleSeconds), accent = BbdColors.Sky, modifier = Modifier.weight(1f))
                MetricTile(label = "Запусков", value = summary.launches.toString(), accent = BbdColors.Mint, modifier = Modifier.weight(1f))
            }
            Spacer(Modifier.height(7.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(7.dp), modifier = Modifier.fillMaxWidth()) {
                MetricTile(label = "В день", value = formatCompactDuration(summary.avgPerDaySeconds), accent = BbdColors.Gold, modifier = Modifier.weight(1f))
                MetricTile(label = "В приложениях", value = formatCompactDuration(summary.appSeconds), accent = BbdColors.Coral, modifier = Modifier.weight(1f))
            }

            Spacer(Modifier.height(10.dp))
            val change = summary.changePercent
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(13.dp))
                    .background(Color(0xFF0B1421).copy(alpha = 0.65f))
                    .border(1.dp, BbdColors.Line.copy(alpha = 0.7f), RoundedCornerShape(13.dp))
                    .padding(horizontal = 11.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (change != null) {
                    val up = change >= 0
                    Icon(
                        painterResource(R.drawable.ic_chart),
                        contentDescription = null,
                        tint = if (up) BbdColors.Amber else BbdColors.Mint,
                        modifier = Modifier.size(14.dp),
                    )
                    Spacer(Modifier.width(7.dp))
                    Text(
                        text = "К прошлому периоду: ${if (up) "+" else ""}${formatPercent(change)}%",
                        style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold, fontFamily = BbdMono),
                        color = if (up) BbdColors.AmberHi else BbdColors.Mint,
                    )
                } else {
                    Icon(painterResource(R.drawable.ic_clock), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(7.dp))
                    Text("Без сравнения", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                }
            }
            if (summary.topApp != null) {
                Spacer(Modifier.height(9.dp))
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(horizontal = 2.dp)) {
                    Icon(painterResource(R.drawable.ic_sparkle), contentDescription = null, tint = BbdColors.Amber, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Чаще всего · ", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                    Text(
                        text = "${summary.topApp.name} · ${formatCompactDuration(summary.topApp.seconds)}",
                        style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                        color = BbdColors.Ivory,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
    }
}

@Composable
private fun SummaryRing(activeSeconds: Long, idleSeconds: Long, totalSeconds: Long) {
    val activeFraction = if (totalSeconds > 0) activeSeconds.toFloat() / totalSeconds else 0f
    val anim by animateFloatAsState(targetValue = activeFraction.coerceIn(0f, 1f), animationSpec = tween(750), label = "ring-active")
    Box(modifier = Modifier.size(96.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val stroke = 9.dp.toPx()
            val inset = stroke / 2f + 1.dp.toPx()
            val arcSize = Size(size.width - inset * 2, size.height - inset * 2)
            val topLeft = Offset(inset, inset)
            drawArc(color = BbdColors.Line, startAngle = -90f, sweepAngle = 360f, useCenter = false, topLeft = topLeft, size = arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            if (totalSeconds > 0) {
                val activeSweep = 360f * anim
                val idleSweep = 360f * (1f - anim)
                if (idleSweep > 2f) {
                    drawArc(
                        color = Color(0xFF3E6282),
                        startAngle = -90f,
                        sweepAngle = (idleSweep - 3f).coerceAtLeast(0f),
                        useCenter = false,
                        topLeft = topLeft,
                        size = arcSize,
                        style = Stroke(stroke - 1.dp.toPx(), cap = StrokeCap.Round),
                    )
                }
                drawArc(
                    brush = Brush.sweepGradient(listOf(BbdColors.Amber, BbdColors.AmberHi, BbdColors.Amber)),
                    startAngle = -90f,
                    sweepAngle = activeSweep,
                    useCenter = false,
                    topLeft = topLeft,
                    size = arcSize,
                    style = Stroke(stroke, cap = StrokeCap.Round),
                )
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = if (totalSeconds > 0) "${(activeFraction * 100f).roundToInt()}%" else "—",
                style = BbdTypography.titleLarge.copy(fontFamily = BbdMono, fontWeight = FontWeight.Bold, fontSize = 19.sp),
                color = BbdColors.Ivory,
            )
            Text("активно", style = BbdTypography.labelSmall.copy(fontSize = 10.sp), color = BbdColors.Muted)
        }
    }
}

@Composable
private fun MetricTile(label: String, value: String, accent: Color, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(Color(0xFF0B1421).copy(alpha = 0.62f))
            .border(1.dp, BbdColors.Line.copy(alpha = 0.75f), RoundedCornerShape(14.dp))
            .padding(horizontal = 9.dp, vertical = 8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(5.5.dp).clip(CircleShape).background(accent))
            Spacer(Modifier.width(5.dp))
            Text(label, style = BbdTypography.labelSmall.copy(fontSize = 10.sp), color = BbdColors.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.height(3.dp))
        Text(
            value,
            style = BbdTypography.titleSmall.copy(fontFamily = BbdMono, fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
            color = BbdColors.Ivory,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

// ---------------------------------------------------------------------------
// Charts
// ---------------------------------------------------------------------------

@Composable
private fun SectionCard(title: String, subtitle: String, content: @Composable () -> Unit) {
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
        Column(Modifier.fillMaxWidth().padding(15.dp)) {
            Text(title, style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
            Spacer(Modifier.height(2.dp))
            Text(subtitle, style = BbdTypography.labelSmall, color = BbdColors.Muted)
            Spacer(Modifier.height(12.dp))
            content()
        }
    }
}

@Composable
private fun ChartEmpty() {
    Box(Modifier.fillMaxWidth().height(110.dp), contentAlignment = Alignment.Center) {
        Text("Нет данных", style = BbdTypography.labelMedium, color = BbdColors.Dim)
    }
}

@Composable
private fun LegendDot(color: Color, label: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(7.dp).clip(CircleShape).background(color))
        Spacer(Modifier.width(6.dp))
        Text(label, style = BbdTypography.labelSmall, color = BbdColors.Muted)
    }
}

@Composable
private fun ActivityBarsChart(points: List<ChartPoint>) {
    val maxValue = points.maxOfOrNull { it.totalSeconds }?.coerceAtLeast(1L) ?: 1L
    val dense = points.size > 10
    val colWidth = if (dense) 34.dp else 48.dp
    val barWidth = if (dense) 14.dp else 24.dp
    val chartHeight = 132.dp
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(if (dense) 2.dp else 8.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        points.forEachIndexed { index, point ->
            Column(modifier = Modifier.width(colWidth), horizontalAlignment = Alignment.CenterHorizontally) {
                if (!dense) {
                    Text(
                        text = if (point.totalSeconds > 0) formatCompactDuration(point.totalSeconds) else "—",
                        style = BbdTypography.labelSmall.copy(fontSize = 9.5.sp),
                        color = BbdColors.TextSecondary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(4.dp))
                }
                val fraction by animateFloatAsState(
                    targetValue = (point.totalSeconds.toFloat() / maxValue.toFloat()).coerceIn(0f, 1f),
                    animationSpec = tween(durationMillis = 650, delayMillis = (index.coerceAtMost(10)) * 25),
                    label = "bar-${point.key}",
                )
                Box(modifier = Modifier.height(chartHeight).width(barWidth), contentAlignment = Alignment.BottomCenter) {
                    if (point.totalSeconds <= 0) {
                        Box(Modifier.fillMaxWidth().height(2.dp).clip(RoundedCornerShape(50)).background(BbdColors.Line))
                    } else {
                        val activePart = if (point.totalSeconds > 0) (point.activeSeconds.toFloat() / point.totalSeconds).coerceIn(0f, 1f) else 0f
                        val totalHeight = (chartHeight * fraction).coerceAtLeast(3.dp)
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(totalHeight)
                                .clip(RoundedCornerShape(topStart = 7.dp, topEnd = 7.dp, bottomStart = 3.dp, bottomEnd = 3.dp)),
                        ) {
                            if (point.idleSeconds > 0) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .weight((1f - activePart).coerceAtLeast(0.02f))
                                        .background(Color(0xFF3E6282))
                                )
                            }
                            if (point.activeSeconds > 0) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .weight(activePart.coerceAtLeast(0.02f))
                                        .background(Brush.verticalGradient(listOf(BbdColors.AmberHi, BbdColors.Amber)))
                                )
                            }
                        }
                    }
                }
                Spacer(Modifier.height(7.dp))
                Text(
                    text = point.label,
                    style = BbdTypography.labelSmall.copy(fontSize = if (dense) 9.5.sp else 10.5.sp, fontWeight = if (point.current) FontWeight.Bold else FontWeight.Medium),
                    color = if (point.current) BbdColors.Amber else BbdColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun ComparisonCard(title: String, subtitle: String, points: List<ChartPoint>) {
    val maxValue = points.maxOfOrNull { it.totalSeconds }?.coerceAtLeast(1L) ?: 1L
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 13.dp)) {
            Row(verticalAlignment = Alignment.Bottom) {
                Text(title, style = BbdTypography.titleSmall.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
                Spacer(Modifier.width(7.dp))
                Text(subtitle, style = BbdTypography.labelSmall, color = BbdColors.Dim, modifier = Modifier.padding(bottom = 1.dp))
                Spacer(Modifier.weight(1f))
                val total = points.sumOf { it.totalSeconds }
                Text(
                    formatCompactDuration(total),
                    style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold, fontFamily = BbdMono),
                    color = BbdColors.Amber,
                )
            }
            Spacer(Modifier.height(11.dp))
            Row(
                modifier = Modifier.fillMaxWidth().height(104.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                points.forEachIndexed { index, point ->
                    val fraction by animateFloatAsState(
                        targetValue = (point.totalSeconds.toFloat() / maxValue.toFloat()).coerceIn(0f, 1f),
                        animationSpec = tween(durationMillis = 600, delayMillis = index * 35),
                        label = "cmp-${point.key}",
                    )
                    Column(
                        modifier = Modifier.weight(1f),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Bottom,
                    ) {
                        Box(
                            modifier = Modifier.weight(1f).fillMaxWidth(),
                            contentAlignment = Alignment.BottomCenter,
                        ) {
                            if (point.totalSeconds <= 0) {
                                Box(Modifier.width(16.dp).height(2.dp).clip(RoundedCornerShape(50)).background(BbdColors.Line))
                            } else {
                                val h = (68.dp * fraction).coerceAtLeast(3.dp)
                                Box(
                                    modifier = Modifier
                                        .width(16.dp)
                                        .height(h)
                                        .clip(RoundedCornerShape(topStart = 5.dp, topEnd = 5.dp, bottomStart = 2.dp, bottomEnd = 2.dp))
                                        .background(
                                            Brush.verticalGradient(
                                                if (point.current) listOf(BbdColors.AmberHi, BbdColors.Amber)
                                                else listOf(Color(0xFF52789A), Color(0xFF33506B))
                                            )
                                        )
                                )
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = point.label,
                            style = BbdTypography.labelSmall.copy(fontSize = 10.sp, fontWeight = if (point.current) FontWeight.Bold else FontWeight.Medium),
                            color = if (point.current) BbdColors.Amber else BbdColors.Muted,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Apps ranking
// ---------------------------------------------------------------------------

@Composable
private fun AppUsageRow(rank: Int, app: AppUsage) {
    val bitmap = remember(app.iconBase64) {
        app.iconBase64?.let { b64 ->
            runCatching {
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
            }.getOrNull()
        }
    }
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier.size(38.dp).clip(RoundedCornerShape(12.dp)).background(Color(0xFF0B1421)).border(1.dp, BbdColors.Line, RoundedCornerShape(12.dp)),
                contentAlignment = Alignment.Center,
            ) {
                if (bitmap != null) {
                    Image(bitmap = bitmap, contentDescription = null, contentScale = ContentScale.Fit, modifier = Modifier.size(25.dp))
                } else {
                    Text(app.name.take(1).uppercase(), style = BbdTypography.titleMedium, color = BbdColors.Amber)
                }
            }
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(app.name, style = BbdTypography.titleSmall.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ivory, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(2.dp))
                Text(
                    text = buildString {
                        append("запусков ${app.launches}")
                        if (app.exe.isNotBlank()) append(" · ${app.exe}")
                    },
                    style = BbdTypography.labelSmall,
                    color = BbdColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    formatCompactDuration(app.seconds),
                    style = BbdTypography.labelLarge.copy(fontSize = 13.sp, fontFamily = BbdMono, fontWeight = FontWeight.SemiBold),
                    color = BbdColors.Ivory,
                )
                Text("${formatPercent(app.percent)}%", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Sky)
            }
        }
        Spacer(Modifier.height(8.dp))
        Box(
            modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(50)).background(BbdColors.Line.copy(alpha = 0.55f)),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth((app.percent / 100.0).toFloat().coerceIn(0f, 1f))
                    .height(5.dp)
                    .clip(RoundedCornerShape(50))
                    .background(
                        Brush.horizontalGradient(
                            if (rank == 1) listOf(BbdColors.Amber, BbdColors.AmberHi)
                            else listOf(Color(0xFF5C82A4), BbdColors.Sky)
                        )
                    )
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

private fun granularityLabel(granularity: String): String = when (granularity) {
    "month" -> "месяцам"
    "year" -> "годам"
    else -> "дням"
}

private fun formatPercent(value: Double): String {
    val rounded = (value * 10.0).roundToInt() / 10.0
    return if (rounded % 1.0 == 0.0) rounded.toInt().toString() else String.format(Locale.US, "%.1f", rounded)
}

private fun formatDay(epochMs: Long): String =
    SimpleDateFormat("dd.MM.yyyy", Locale.getDefault()).format(Date(epochMs))

/** DatePicker returns UTC midnight for the selected calendar date; convert it to local day start. */
private fun localStartOfDayMs(utcPickerMs: Long): Long {
    val date = Instant.ofEpochMilli(utcPickerMs).atZone(ZoneOffset.UTC).toLocalDate()
    return date.atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli()
}

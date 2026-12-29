package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.PlayResult
import com.byebyedima.mobile.core.RobloxProfile
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.PlayUiState
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.bbdFieldColors
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlin.math.cos
import kotlin.math.sin

/**
 * "Играть": no auto-launch on tap. The screen offers a choice:
 *  * join the public place of the entered Roblox nickname (PC resolves the
 *    account and connects directly to its place), optionally with an explicit
 *    place link / ID;
 *  * or just open Roblox Player on the PC (Roblox uses its saved PC session).
 */
@Composable
fun PlayScreen(
    state: PlayUiState,
    connState: ConnectionUiState,
    profile: RobloxProfile,
    onBack: () -> Unit,
    onPlay: (mode: String, username: String, place: String) -> Unit,
    onRestore: () -> Unit,
    onSyncState: () -> Unit,
    onOpenConnect: () -> Unit,
) {
    LaunchedEffect(Unit) { onSyncState() }
    val connected = connState.status == ConnectionStatus.CONNECTED
    val busy = state is PlayUiState.Sending || state is PlayUiState.Restoring
    val sending = state as? PlayUiState.Sending
    var username by rememberSaveable { mutableStateOf("") }
    var place by rememberSaveable { mutableStateOf("") }
    var formError by rememberSaveable { mutableStateOf<String?>(null) }

    LaunchedEffect(profile.username) {
        if (username.isBlank() && profile.username.isNotBlank()) username = profile.username
    }
    LaunchedEffect(profile.place) {
        if (place.isBlank() && profile.place.isNotBlank()) place = profile.place
    }

    val submitPlace = {
        formError = null
        val u = username.trim()
        val p = place.trim()
        if (!connected) {
            onOpenConnect()
        } else if (p.isNotEmpty()) {
            onPlay("place", u, p)
        } else if (u.isEmpty()) {
            formError = "Введите ник Roblox или ссылку / ID плейса"
        } else {
            onPlay("account_place", u, "")
        }
    }
    val submitLaunch = {
        formError = null
        if (!connected) onOpenConnect() else onPlay("launch", username.trim(), "")
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Coral) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(title = "Играть", onBack = onBack)

            if (connState.status == ConnectionStatus.NOT_CONFIGURED && state !is PlayUiState.Active) {
                Column(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    EmptyState(
                        icon = R.drawable.ic_gamepad,
                        title = "ПК не подключён",
                        subtitle = "Roblox запускается на компьютере.",
                        accent = BbdColors.Coral,
                    )
                    Spacer(Modifier.height(12.dp))
                    GradientButton(
                        text = "Подключить компьютер",
                        onClick = onOpenConnect,
                        gradient = BbdColors.GradPlay,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_wifi,
                    )
                }
                return@Column
            }

            Column(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Spacer(Modifier.height(2.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    PlayStage(
                        sending = state is PlayUiState.Sending && state.mode != "restore",
                        active = state is PlayUiState.Active || state is PlayUiState.Restoring,
                        modifier = Modifier.size(150.dp),
                    )
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(
                            text = "Roblox",
                            style = BbdTypography.headlineLarge.copy(fontSize = 34.sp, lineHeight = 36.sp),
                            color = BbdColors.Ivory,
                        )
                        Spacer(Modifier.height(3.dp))
                        val isNotInstalled = state is PlayUiState.Error && state.code == "roblox_not_installed"
                        val subtitle = when {
                            isNotInstalled -> "Roblox Player не найден на ПК"
                            state is PlayUiState.Sending && state.mode == "account_place" -> "Ищем аккаунт и плейс…"
                            state is PlayUiState.Sending && state.mode == "place" -> "Подключаемся к плейсу…"
                            state is PlayUiState.Sending && state.mode == "restore" -> "Возвращаем окна…"
                            state is PlayUiState.Sending -> "Запускаем Roblox…"
                            state is PlayUiState.Active -> if (state.result.foreground) "Окно Roblox впереди" else "Окно не вышло вперёд"
                            state is PlayUiState.Restoring -> "Возвращаем окна…"
                            state is PlayUiState.Restored -> "Окна возвращены"
                            state is PlayUiState.Error -> "Не удалось выполнить"
                            else -> "Выберите, как зайти"
                        }
                        Text(subtitle, style = BbdTypography.bodySmall, color = BbdColors.Muted)
                        if (state is PlayUiState.Active) {
                            Spacer(Modifier.height(4.dp))
                            val res = state.result
                            val target = when (res.mode) {
                                "place" -> "Плейс ${res.placeName ?: ("#" + (res.placeId ?: "?"))}"
                                "account_place" -> "Плейс ${res.placeName ?: ""}" + (res.placeId?.let { " #$it" } ?: "")
                                else -> "Roblox Player"
                            }
                            NightTag(target.trim(), if (res.mode == "launch") BbdColors.Coral else BbdColors.Mint)
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))

                // ---- Launch chooser ------------------------------------------
                NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Coral) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            AccentIconTile(icon = R.drawable.ic_person, accent = BbdColors.Coral, size = 36.dp, iconSize = 18.dp)
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text("Как зайти в Roblox", style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
                                Text("Ник сохранится на ПК", style = BbdTypography.labelSmall, color = BbdColors.Muted)
                            }
                        }
                        Spacer(Modifier.height(11.dp))
                        OutlinedTextField(
                            value = username,
                            onValueChange = { raw ->
                                username = raw.trim().removePrefix("@").filter {
                                    it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '_'
                                }.take(20)
                                formError = null
                            },
                            label = { Text("Ник или логин Roblox") },
                            placeholder = { Text("например RobloxFan_2014") },
                            singleLine = true,
                            leadingIcon = {
                                Icon(painterResource(R.drawable.ic_person), contentDescription = null, modifier = Modifier.size(19.dp))
                            },
                            shape = RoundedCornerShape(15.dp),
                            colors = bbdFieldColors(BbdColors.Coral),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, imeAction = ImeAction.Next),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(Modifier.height(9.dp))
                        OutlinedTextField(
                            value = place,
                            onValueChange = { place = it.take(200); formError = null },
                            label = { Text("Плейс: ссылка или ID") },
                            placeholder = { Text("необязательно — из аккаунта") },
                            singleLine = true,
                            shape = RoundedCornerShape(15.dp),
                            colors = bbdFieldColors(BbdColors.Coral),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = if (place.isBlank()) {
                                if (username.isBlank()) "Введите ник — ПК найдёт ваш публичный плейс и зайдёт в него."
                                else "ПК найдёт публичный плейс аккаунта @$username и подключится к нему."
                            } else {
                                "ПК зайдёт в указанный плейс. Ник сохранится в профиле."
                            },
                            style = BbdTypography.labelSmall.copy(lineHeight = 15.sp),
                            color = BbdColors.Muted,
                            modifier = Modifier.padding(horizontal = 2.dp),
                        )
                        Spacer(Modifier.height(11.dp))
                        val placeLoading = sending != null && (sending.mode == "place" || sending.mode == "account_place")
                        GradientButton(
                            text = when {
                                sending?.mode == "account_place" -> "Ищем плейс аккаунта…"
                                sending?.mode == "place" -> "Заходим на плейс…"
                                place.isNotBlank() -> "Зайти на плейс"
                                else -> "Зайти на плейс аккаунта"
                            },
                            onClick = { submitPlace() },
                            gradient = if (place.isBlank()) BbdColors.GradPlay else BbdColors.GradUpdate,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_gamepad,
                            enabled = connected && !busy,
                            loading = placeLoading,
                            height = 54.dp,
                        )
                        Spacer(Modifier.height(8.dp))
                        GhostButton(
                            text = when {
                                sending?.mode == "launch" -> "Запускаем Roblox…"
                                else -> "Зайти в Roblox"
                            },
                            onClick = { submitLaunch() },
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_play,
                            enabled = connected && !busy,
                            height = 48.dp,
                        )
                        Spacer(Modifier.height(7.dp))
                        Text(
                            text = "«Зайти в Roblox» открывает клиент на ПК — вход в аккаунт происходит в окне Roblox (сохранённая сессия).",
                            style = BbdTypography.labelSmall.copy(fontSize = 10.5.sp, lineHeight = 14.sp),
                            color = BbdColors.Dim,
                        )
                    }
                }

                if (formError != null) {
                    Spacer(Modifier.height(9.dp))
                    InlineError(formError ?: "", modifier = Modifier.fillMaxWidth())
                }
                if (state is PlayUiState.Error) {
                    Spacer(Modifier.height(9.dp))
                    if (state.code == "roblox_not_installed") {
                        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(20.dp), accent = BbdColors.Coral) {
                            Column(
                                modifier = Modifier.fillMaxWidth().padding(14.dp),
                                horizontalAlignment = Alignment.CenterHorizontally,
                            ) {
                                Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Coral, modifier = Modifier.size(24.dp))
                                Spacer(Modifier.height(5.dp))
                                Text("Нет Roblox Player", style = BbdTypography.titleSmall, color = BbdColors.Ivory)
                                Text(
                                    "Установите Roblox Player с roblox.com на ПК и повторите.",
                                    style = BbdTypography.bodySmall,
                                    color = BbdColors.Muted,
                                    textAlign = TextAlign.Center,
                                )
                            }
                        }
                    } else {
                        InlineError(state.message, modifier = Modifier.fillMaxWidth())
                    }
                }

                // ---- Result / restore card ----------------------------------
                val activeResult: PlayResult? = when (state) {
                    is PlayUiState.Active -> state.result
                    is PlayUiState.Restoring -> state.result
                    else -> null
                }
                if (activeResult != null) {
                    Spacer(Modifier.height(10.dp))
                    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), accent = BbdColors.Mint) {
                        Column(Modifier.padding(horizontal = 15.dp, vertical = 12.dp)) {
                            InfoRow("Запуск", launchModeLabel(activeResult))
                            if (!activeResult.username.isNullOrBlank()) {
                                Spacer(Modifier.height(8.dp))
                                InfoRow("Аккаунт", "@${activeResult.username}")
                            }
                            if (activeResult.placeId != null) {
                                Spacer(Modifier.height(8.dp))
                                InfoRow("Плейс ID", activeResult.placeId.toString())
                            }
                            Spacer(Modifier.height(8.dp))
                            InfoRow("Окно впереди", if (activeResult.foreground) "да" else "нет")
                            Spacer(Modifier.height(8.dp))
                            InfoRow("Свёрнуто окон", activeResult.minimized.toString())
                            Spacer(Modifier.height(12.dp))
                            GradientButton(
                                text = if (state is PlayUiState.Restoring) "Возвращаем окна…" else "Вернуть окна",
                                onClick = onRestore,
                                gradient = BbdColors.GradFreeze,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_restore,
                                loading = state is PlayUiState.Restoring,
                                enabled = connected && !busy,
                                height = 50.dp,
                            )
                            Spacer(Modifier.height(8.dp))
                            GhostButton(
                                text = "Повторить запуск",
                                onClick = {
                                    when (activeResult.mode) {
                                        "place" -> onPlay("place", activeResult.username ?: username.trim(), activeResult.placeId?.toString() ?: place.trim())
                                        "account_place" -> onPlay("account_place", activeResult.username ?: username.trim(), "")
                                        else -> onPlay("launch", activeResult.username ?: username.trim(), "")
                                    }
                                },
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_refresh,
                                enabled = connected && !busy,
                                height = 46.dp,
                            )
                        }
                    }
                } else if (state is PlayUiState.Restored) {
                    Spacer(Modifier.height(10.dp))
                    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), accent = BbdColors.Mint) {
                        Column(Modifier.padding(horizontal = 15.dp, vertical = 12.dp)) {
                            InfoRow("Возвращено окон", state.restored.toString())
                            Spacer(Modifier.height(8.dp))
                            InfoRow("Roblox", "остался открыт")
                            Spacer(Modifier.height(8.dp))
                            InfoRow("Другие приложения", "не закрываются")
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }
}

private fun launchModeLabel(res: PlayResult): String = when (res.mode) {
    "place" -> "Плейс" + (res.placeName?.let { " «$it»" } ?: "") + (res.placeId?.let { " #$it" } ?: "")
    "account_place" -> "Плейс аккаунта" + (res.placeName?.let { " «$it»" } ?: "")
    else -> "Roblox Player"
}

@Composable
private fun PlayStage(sending: Boolean, active: Boolean, modifier: Modifier = Modifier) {
    val transition = rememberInfiniteTransition(label = "play-stage")
    val spin by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(if (sending) 2600 else 20000, easing = LinearEasing), RepeatMode.Restart),
        label = "stage-spin",
    )
    val counterSpin by transition.animateFloat(
        initialValue = 360f,
        targetValue = 0f,
        animationSpec = infiniteRepeatable(tween(if (sending) 5200 else 28000, easing = LinearEasing), RepeatMode.Restart),
        label = "stage-counter",
    )
    val pulse by transition.animateFloat(
        initialValue = 0.96f,
        targetValue = 1.045f,
        animationSpec = infiniteRepeatable(tween(if (active) 900 else 2000, easing = LinearEasing), RepeatMode.Reverse),
        label = "stage-pulse",
    )
    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            val c = Offset(size.width / 2f, size.height / 2f)
            val outer = size.minDimension * 0.46f
            for (i in 0 until 44) {
                val a = Math.toRadians(i * (360.0 / 44) - 90.0)
                val major = i % 4 == 0
                val r1 = outer - (if (major) 6f else 3f) * density
                drawLine(
                    color = if (major) BbdColors.Muted.copy(alpha = 0.55f) else BbdColors.Dim.copy(alpha = 0.45f),
                    start = Offset(c.x + cos(a).toFloat() * r1, c.y + sin(a).toFloat() * r1),
                    end = Offset(c.x + cos(a).toFloat() * outer, c.y + sin(a).toFloat() * outer),
                    strokeWidth = (if (major) 1.6f else 1f) * density,
                    cap = StrokeCap.Round,
                )
            }
            rotate(counterSpin, pivot = c) {
                val r = outer * 0.84f
                for (i in 0 until 3) {
                    drawArc(
                        color = (if (active) BbdColors.Mint else BbdColors.Coral).copy(alpha = 0.55f),
                        startAngle = i * 120f,
                        sweepAngle = 58f,
                        useCenter = false,
                        topLeft = Offset(c.x - r, c.y - r),
                        size = Size(r * 2f, r * 2f),
                        style = Stroke(width = 2f * density, cap = StrokeCap.Round),
                    )
                }
            }
            rotate(spin, pivot = c) {
                val r = outer * 0.84f
                drawCircle(BbdColors.AmberHi, radius = 2.8f * density, center = Offset(c.x, c.y - r))
                if (sending) drawCircle(BbdColors.Coral, radius = 2f * density, center = Offset(c.x, c.y + r))
            }
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(BbdColors.Coral.copy(alpha = if (active) 0.20f else 0.10f), Color.Transparent),
                    center = c,
                    radius = outer * 0.95f,
                ),
                radius = outer * 0.95f,
            )
        }
        Box(
            modifier = Modifier
                .size(86.dp)
                .graphicsLayer {
                    scaleX = if (sending) pulse else 1f
                    scaleY = if (sending) pulse else 1f
                }
                .clip(RoundedCornerShape(28.dp))
                .background(Brush.verticalGradient(BbdColors.GradPlay))
                .border(1.dp, BbdColors.Ivory.copy(alpha = 0.35f), RoundedCornerShape(28.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painterResource(R.drawable.ic_gamepad),
                contentDescription = null,
                tint = BbdColors.Ink0,
                modifier = Modifier.size(42.dp),
            )
        }
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.Medium), color = BbdColors.Muted)
        Spacer(Modifier.weight(1f))
        Spacer(Modifier.width(12.dp))
        Text(
            value,
            style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.SemiBold, fontFamily = BbdMono, fontSize = 12.sp),
            color = BbdColors.Ivory,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.End,
        )
    }
}

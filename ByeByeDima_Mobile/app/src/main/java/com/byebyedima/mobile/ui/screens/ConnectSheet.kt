package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.DiscoveredPc
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.DiscoveryUiState
import com.byebyedima.mobile.ui.PairingUiState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GlassSurface
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.IconCircleButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlinx.coroutines.delay

private val HOST_REGEX = Regex("^[A-Za-z0-9]([A-Za-z0-9.\\-]{1,60}[A-Za-z0-9])?$")

/**
 * Bottom-sheet connection manager. Pairing is automatic and requires no confirmation
 * on the PC: the phone verifies the PC's HMAC proof and pins its TLS certificate.
 */
@Composable
fun ConnectSheetContent(
    connState: ConnectionUiState,
    pairing: PairingUiState,
    discovery: DiscoveryUiState,
    onDismiss: () -> Unit,
    onScan: () -> Unit,
    onPair: (String, Int, DiscoveredPc?) -> Unit,
    onCancelPairing: () -> Unit,
    onReconnect: () -> Unit,
    onForget: () -> Unit,
    onFinishSuccess: () -> Unit,
) {
    LaunchedEffect(pairing) {
        if (pairing is PairingUiState.Success) {
            delay(1000)
            onFinishSuccess()
        }
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .navigationBarsPadding()
            .padding(horizontal = 20.dp)
            .padding(bottom = 26.dp),
    ) {
        when (pairing) {
            is PairingUiState.Connecting -> AutoPairingView(state = pairing, onCancel = onCancelPairing)
            is PairingUiState.Success -> PairingSuccessView(pcName = pairing.pcName)
            else -> ConnectMainView(
                connState = connState,
                pairingError = (pairing as? PairingUiState.Error)?.message,
                discovery = discovery,
                onDismiss = onDismiss,
                onScan = onScan,
                onPair = onPair,
                onReconnect = onReconnect,
                onForget = onForget,
            )
        }
    }
}

@Composable
private fun ConnectMainView(
    connState: ConnectionUiState,
    pairingError: String?,
    discovery: DiscoveryUiState,
    onDismiss: () -> Unit,
    onScan: () -> Unit,
    onPair: (String, Int, DiscoveredPc?) -> Unit,
    onReconnect: () -> Unit,
    onForget: () -> Unit,
) {
    var host by rememberSaveable { mutableStateOf("") }
    var port by rememberSaveable { mutableStateOf("47822") }
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Text("Подключение", style = BbdTypography.titleLarge.copy(fontSize = 23.sp), color = BbdColors.TextPrimary)
        Spacer(Modifier.weight(1f))
        IconCircleButton(icon = R.drawable.ic_close, contentDescription = "Закрыть", onClick = onDismiss)
    }
    Spacer(Modifier.height(10.dp))
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Color(0x1438BDF8))
            .border(1.dp, Color(0x2E38BDF8), RoundedCornerShape(16.dp))
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painterResource(R.drawable.ic_sparkle), contentDescription = null, tint = Color(0xFF7DD3FC), modifier = Modifier.size(17.dp))
        Spacer(Modifier.width(9.dp))
        Text(
            text = "Подключение происходит автоматически и безопасно — подтверждать что-либо на компьютере не нужно.",
            style = BbdTypography.labelMedium.copy(lineHeight = 16.sp),
            color = Color(0xFFBAE6FD),
        )
    }
    Spacer(Modifier.height(14.dp))

    val hasActivePairing = connState.pcId != null && connState.host != null && !connState.authLost
    if (hasActivePairing) {
        PairedCard(connState = connState, onReconnect = onReconnect, onForget = onForget)
        Spacer(Modifier.height(14.dp))
        Text(
            "Чтобы подключить другой компьютер, сначала нажмите «Забыть».",
            style = BbdTypography.labelMedium,
            color = BbdColors.TextTertiary,
        )
        Spacer(Modifier.height(6.dp))
    } else {
        if (connState.authLost) {
            InlineError("Связь с «${connState.pcName ?: "компьютером"}» потеряна. Подключите его заново — это произойдёт автоматически, без подтверждения на ПК.")
            Spacer(Modifier.height(14.dp))
        }
        if (pairingError != null) {
            InlineError(pairingError)
            Spacer(Modifier.height(14.dp))
        }

        // ---- Wi-Fi discovery -------------------------------------------------
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("В сети Wi-Fi", style = BbdTypography.titleMedium, color = BbdColors.TextPrimary)
            Spacer(Modifier.weight(1f))
            if (discovery.scanning) {
                CircularProgressIndicator(color = BbdColors.Ice, strokeWidth = 2.dp, modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(7.dp))
                Text("Поиск…", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
            } else {
                val interaction = remember { MutableInteractionSource() }
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(50))
                        .clickable(interactionSource = interaction, indication = null) { onScan() }
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(painterResource(R.drawable.ic_refresh), contentDescription = null, tint = BbdColors.Ice, modifier = Modifier.size(15.dp))
                    Spacer(Modifier.width(5.dp))
                    Text("Искать", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ice)
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        when {
            discovery.scanning && discovery.results.isEmpty() -> ScanningCard()
            discovery.results.isNotEmpty() -> {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    discovery.results.forEach { pc ->
                        DiscoveredPcCard(pc = pc, onClick = { onPair(pc.host, pc.port, pc) })
                    }
                }
            }
            discovery.hasScanned -> {
                GlassSurface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(20.dp),
                    background = Brush.linearGradient(listOf(Color(0x14FFFFFF), Color(0x08FFFFFF))),
                ) {
                    Row(modifier = Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_wifi), contentDescription = null, tint = BbdColors.TextTertiary, modifier = Modifier.size(20.dp))
                        Spacer(Modifier.width(10.dp))
                        Column {
                            Text("Компьютер не найден в этой сети", style = BbdTypography.titleSmall, color = BbdColors.TextPrimary)
                            Text("Проверьте, что ПК и телефон в одной Wi-Fi сети, или введите IP-адрес компьютера вручную.", style = BbdTypography.labelMedium.copy(lineHeight = 16.sp), color = BbdColors.TextSecondary)
                        }
                    }
                }
            }
            else -> Unit
        }

        Spacer(Modifier.height(20.dp))

        // ---- Manual IP / port --------------------------------------------------
        Text("По IP-адресу", style = BbdTypography.titleMedium, color = BbdColors.TextPrimary)
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
            val fieldColors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = Color(0xFF67E8F9),
                unfocusedBorderColor = Color(0x33FFFFFF),
                focusedTextColor = BbdColors.TextPrimary,
                unfocusedTextColor = BbdColors.TextPrimary,
                cursorColor = Color(0xFF67E8F9),
                focusedContainerColor = Color(0x0FFFFFFF),
                unfocusedContainerColor = Color(0x0AFFFFFF),
                focusedLabelColor = Color(0xFF7DD3FC),
                unfocusedLabelColor = BbdColors.TextSecondary,
                focusedPlaceholderColor = BbdColors.TextTertiary,
                unfocusedPlaceholderColor = BbdColors.TextTertiary,
            )
            OutlinedTextField(
                value = host,
                onValueChange = { host = it.trim().take(63) },
                modifier = Modifier.weight(1.6f),
                label = { Text("IP-адрес") },
                placeholder = { Text("192.168.1.10") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = fieldColors,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
            )
            OutlinedTextField(
                value = port,
                onValueChange = { value -> port = value.filter { it.isDigit() }.take(5) },
                modifier = Modifier.weight(1f),
                label = { Text("Порт") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = fieldColors,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
            )
        }
        val hostValid = HOST_REGEX.matches(host) && host.isNotEmpty()
        val portInt = port.toIntOrNull()
        val portValid = portInt != null && portInt in 1..65535
        if (host.isNotBlank() && !hostValid) {
            Spacer(Modifier.height(6.dp))
            Text("Введите IP-адрес или имя компьютера, например 192.168.1.10", style = BbdTypography.labelMedium, color = BbdColors.Danger)
        } else if (port.isNotBlank() && !portValid) {
            Spacer(Modifier.height(6.dp))
            Text("Порт должен быть от 1 до 65535", style = BbdTypography.labelMedium, color = BbdColors.Danger)
        }
        Spacer(Modifier.height(12.dp))
        GradientButton(
            text = "Подключить автоматически",
            onClick = { if (hostValid && portValid) onPair(host, portInt ?: 47822, null) },
            modifier = Modifier.fillMaxWidth(),
            gradient = BbdColors.GradFreeze,
            enabled = hostValid && portValid,
            icon = R.drawable.ic_wifi,
            height = 56.dp,
        )
    }

    Spacer(Modifier.height(18.dp))
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
        Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.TextTertiary, modifier = Modifier.size(14.dp))
        Spacer(Modifier.width(6.dp))
        Text("Защищённое TLS-соединение с проверкой подлинности компьютера", style = BbdTypography.labelMedium.copy(fontSize = 11.5.sp), color = BbdColors.TextTertiary)
    }
}

@Composable
private fun PairedCard(connState: ConnectionUiState, onReconnect: () -> Unit, onForget: () -> Unit) {
    val dotColor = when (connState.status) {
        ConnectionStatus.CONNECTED -> BbdColors.Success
        ConnectionStatus.CONNECTING -> BbdColors.Warning
        else -> BbdColors.Danger
    }
    val statusText = when (connState.status) {
        ConnectionStatus.CONNECTED -> "Подключено"
        ConnectionStatus.CONNECTING -> "Подключение…"
        else -> connState.lastError ?: "Нет связи"
    }
    GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier.size(46.dp).clip(RoundedCornerShape(15.dp)).background(Brush.linearGradient(BbdColors.GradFreeze)),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = Color(0xFF06121A), modifier = Modifier.size(24.dp))
                }
                Spacer(Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(connState.pcName ?: "Компьютер", style = BbdTypography.titleMedium, color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(
                        text = "${connState.host ?: "?"}:${connState.port ?: 47822}" + (connState.pcVersion?.takeIf { it.isNotBlank() }?.let { " · v$it" } ?: ""),
                        style = BbdTypography.labelMedium,
                        color = BbdColors.TextSecondary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            Spacer(Modifier.height(12.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(color = dotColor, size = 8.dp, pulsing = connState.status != ConnectionStatus.CONNECTED)
                Spacer(Modifier.width(7.dp))
                Text(statusText, style = BbdTypography.labelMedium, color = if (connState.status == ConnectionStatus.CONNECTED) BbdColors.Success else BbdColors.TextSecondary, maxLines = 2)
            }
            Spacer(Modifier.height(14.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                GhostButton(
                    text = "Переподключить",
                    onClick = onReconnect,
                    modifier = Modifier.weight(1.3f),
                    icon = R.drawable.ic_refresh,
                    height = 48.dp,
                    enabled = connState.status != ConnectionStatus.CONNECTING,
                )
                GhostButton(
                    text = "Забыть",
                    onClick = onForget,
                    modifier = Modifier.weight(0.8f),
                    contentColor = BbdColors.Danger,
                    height = 48.dp,
                )
            }
        }
    }
}

@Composable
private fun ScanningCard() {
    val transition = rememberInfiniteTransition(label = "scan-radar")
    val wave by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1600, easing = FastOutSlowInEasing), RepeatMode.Restart),
        label = "radar-wave",
    )
    GlassSurface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(22.dp),
        background = Brush.linearGradient(listOf(Color(0x1438BDF8), Color(0x0A0A0A18))),
        borderBrush = Brush.linearGradient(listOf(Color(0x5538BDF8), Color(0x1438BDF8))),
    ) {
        Row(modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(modifier = Modifier.size(42.dp), contentAlignment = Alignment.Center) {
                Canvas(Modifier.matchParentSize()) {
                    drawCircle(color = Color(0xFF38BDF8).copy(alpha = (1f - wave) * 0.35f), radius = size.minDimension * (0.35f + 0.62f * wave))
                }
                Icon(painterResource(R.drawable.ic_wifi), contentDescription = null, tint = Color(0xFF7DD3FC), modifier = Modifier.size(20.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column {
                Text("Ищем компьютеры в сети…", style = BbdTypography.titleSmall, color = BbdColors.TextPrimary)
                Text("System32_cmd отвечает на UDP-запрос", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
            }
        }
    }
}

@Composable
private fun DiscoveredPcCard(pc: DiscoveredPc, onClick: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val shape = RoundedCornerShape(20.dp)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(Brush.linearGradient(listOf(Color(0xFF12121E), Color(0xFF0C0C16))))
            .border(1.dp, Brush.linearGradient(listOf(Color(0x3338BDF8), Color(0x14FFFFFF))), shape)
            .bounceClick(interaction, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier.size(42.dp).clip(RoundedCornerShape(14.dp)).background(Brush.linearGradient(BbdColors.GradFreeze)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = Color(0xFF06121A), modifier = Modifier.size(22.dp))
        }
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(pc.name, style = BbdTypography.titleMedium, color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                text = "${pc.host}:${pc.port}" + (if (pc.version.isNotBlank()) " · v${pc.version}" else ""),
                style = BbdTypography.labelMedium,
                color = BbdColors.TextSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text("Нажмите, чтобы подключиться автоматически", style = BbdTypography.labelSmall, color = Color(0xFF7DD3FC))
        }
        Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, tint = BbdColors.TextTertiary, modifier = Modifier.size(22.dp))
    }
}

@Composable
private fun AutoPairingView(state: PairingUiState.Connecting, onCancel: () -> Unit) {
    Column(modifier = Modifier.fillMaxWidth().padding(vertical = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(modifier = Modifier.size(82.dp), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(color = Color(0xFF67E8F9), strokeWidth = 3.dp, modifier = Modifier.size(72.dp))
            Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = Color(0xFF7DD3FC), modifier = Modifier.size(30.dp))
        }
        Spacer(Modifier.height(18.dp))
        Text("Подключаем «${state.pcName}»", style = BbdTypography.titleLarge, color = BbdColors.TextPrimary, textAlign = TextAlign.Center)
        Spacer(Modifier.height(6.dp))
        Text(
            "Проверяем подлинность компьютера по общему ключу и защищаем соединение. Подтверждение на компьютере не требуется.",
            style = BbdTypography.bodySmall,
            color = BbdColors.TextSecondary,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusDot(color = BbdColors.Ice, size = 8.dp, pulsing = true)
            Spacer(Modifier.width(7.dp))
            Text("${state.host}:${state.port}", style = BbdTypography.labelMedium, color = BbdColors.TextTertiary)
        }
        Spacer(Modifier.height(22.dp))
        GhostButton(text = "Отмена", onClick = onCancel, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
private fun PairingSuccessView(pcName: String) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(vertical = 26.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier.size(84.dp).clip(CircleShape).background(Brush.linearGradient(BbdColors.GradUpdate)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = Color(0xFF06120C), modifier = Modifier.size(40.dp))
        }
        Spacer(Modifier.height(18.dp))
        Text("Компьютер подключён", style = BbdTypography.titleLarge, color = BbdColors.TextPrimary)
        Spacer(Modifier.height(4.dp))
        Text(pcName, style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
    }
}

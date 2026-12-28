package com.byebyedima.mobile.ui.components

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.gestures.snapping.rememberSnapFlingBehavior
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlin.math.abs
import kotlinx.coroutines.launch

/**
 * Tactile vertical wheel: five rows, the middle one is selected. Dragging or
 * tapping a row scrolls with a snap fling; the nearest row to the center wins.
 */
@Composable
fun WheelPicker(
    values: List<Int>,
    value: Int,
    onValueChange: (Int) -> Unit,
    modifier: Modifier = Modifier,
    itemHeight: Dp = 36.dp,
    accent: Color = BbdColors.Amber,
    label: String? = null,
) {
    if (values.isEmpty()) return
    val startIndex = values.indexOf(value).takeIf { it >= 0 } ?: 0
    val state = rememberLazyListState(initialFirstVisibleItemIndex = startIndex)
    val fling = rememberSnapFlingBehavior(lazyListState = state)
    val haptic = LocalHapticFeedback.current
    val scope = rememberCoroutineScope()
    val centerIndex by remember {
        derivedStateOf {
            val layout = state.layoutInfo
            val center = (layout.viewportStartOffset + layout.viewportEndOffset) / 2f
            layout.visibleItemsInfo.minByOrNull { abs(it.offset + it.size / 2f - center) }?.index
                ?: state.firstVisibleItemIndex
        }
    }
    var lastTick by remember { mutableStateOf<Int?>(null) }

    LaunchedEffect(centerIndex) {
        val v = values.getOrNull(centerIndex) ?: return@LaunchedEffect
        val previous = lastTick
        lastTick = v
        if (previous != null && previous != v) {
            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        }
        if (v != value) onValueChange(v)
    }
    LaunchedEffect(value) {
        val idx = values.indexOf(value)
        if (idx >= 0 && idx != centerIndex) {
            state.scrollToItem(idx)
        }
    }

    Column(modifier = modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            modifier = Modifier.fillMaxWidth().height(itemHeight * 5),
            contentAlignment = Alignment.Center,
        ) {
            // Selection band behind the list.
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(itemHeight)
                    .clip(RoundedCornerShape(13.dp))
                    .background(accent.copy(alpha = 0.085f))
                    .border(1.dp, accent.copy(alpha = 0.34f), RoundedCornerShape(13.dp))
            )
            LazyColumn(
                state = state,
                modifier = Modifier.fillMaxSize(),
                flingBehavior = fling,
                contentPadding = PaddingValues(vertical = itemHeight * 2),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                items(values.size) { index ->
                    val itemValue = values[index]
                    val selected = index == centerIndex
                    val scale by animateFloatAsState(
                        targetValue = if (selected) 1.08f else 0.9f,
                        animationSpec = spring(dampingRatio = 0.7f, stiffness = 480f),
                        label = "wheel-scale",
                    )
                    val alpha by animateFloatAsState(
                        targetValue = if (selected) 1f else 0.38f,
                        animationSpec = spring(dampingRatio = 0.8f, stiffness = 480f),
                        label = "wheel-alpha",
                    )
                    val interaction = remember { MutableInteractionSource() }
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(itemHeight)
                            .clickable(interactionSource = interaction, indication = null) {
                                scope.launch { state.animateScrollToItem(index) }
                            },
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = itemValue.toString().padStart(2, '0'),
                            style = BbdTypography.titleLarge.copy(
                                fontFamily = BbdMono,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                fontSize = 23.sp,
                                lineHeight = 26.sp,
                                letterSpacing = 0.sp,
                            ),
                            color = if (selected) accent else BbdColors.Ivory,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.graphicsLayer {
                                scaleX = scale
                                scaleY = scale
                                this.alpha = alpha
                            },
                        )
                    }
                }
            }
        }
        if (label != null) {
            Text(label, style = BbdTypography.labelSmall, color = BbdColors.Dim)
        }
    }
}

/** Hours / minutes / seconds trio built from three wheels. */
@Composable
fun TimeWheelRow(
    hours: Int,
    minutes: Int,
    seconds: Int,
    onHours: (Int) -> Unit,
    onMinutes: (Int) -> Unit,
    onSeconds: (Int) -> Unit,
    modifier: Modifier = Modifier,
    accent: Color = BbdColors.Amber,
    labels: Triple<String, String, String> = Triple("часы", "минуты", "секунды"),
) {
    Row(
        modifier = modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        WheelPicker(
            values = (0..23).toList(),
            value = hours.coerceIn(0, 23),
            onValueChange = onHours,
            modifier = Modifier.weight(1f),
            accent = accent,
            label = labels.first,
        )
        Text(
            ":",
            style = BbdTypography.titleLarge.copy(fontFamily = BbdMono, fontSize = 24.sp, fontWeight = FontWeight.Bold),
            color = BbdColors.Dim,
            modifier = Modifier.graphicsLayer { translationY = (-7).dp.toPx() },
        )
        WheelPicker(
            values = (0..59).toList(),
            value = minutes.coerceIn(0, 59),
            onValueChange = onMinutes,
            modifier = Modifier.weight(1f),
            accent = accent,
            label = labels.second,
        )
        Text(
            ":",
            style = BbdTypography.titleLarge.copy(fontFamily = BbdMono, fontSize = 24.sp, fontWeight = FontWeight.Bold),
            color = BbdColors.Dim,
            modifier = Modifier.graphicsLayer { translationY = (-7).dp.toPx() },
        )
        WheelPicker(
            values = (0..59).toList(),
            value = seconds.coerceIn(0, 59),
            onValueChange = onSeconds,
            modifier = Modifier.weight(1f),
            accent = accent,
            label = labels.third,
        )
    }
}

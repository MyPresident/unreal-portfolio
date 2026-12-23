// First-person player: recoil and landing springs, stepped at 1/240 s or less so they feel the same at any frame rate.
// Excerpt: it shows the logic and does not build on its own.

struct FFPSpring
{
	float X = 0.0f;
	float V = 0.0f;
	void Step(float Target, float Freq, float Dt)
	{
		const float W = FMath::Max(Freq, 0.1f);   // angular frequency: settles in roughly 4/W seconds
		float Left = Dt;
		while (Left > 0.0f)
		{
			const float H = FMath::Min(Left, 1.0f / 240.0f);
			const float A = W * W * (Target - X) - 2.0f * W * V;
			V += A * H;
			X += V * H;
			Left -= H;
		}
	}
	/** Recoil-style spring: x(t) = v0 * t * e^(-w t), peaking at t = 1/w. */
	void StepImpulse(float Omega, float Dt)
	{
		float Left = Dt;
		while (Left > 0.0f)
		{
			const float H = FMath::Min(Left, 1.0f / 240.0f);
			const float A = -Omega * Omega * X - 2.0f * Omega * V;
			V += A * H;
			X += V * H;
			Left -= H;
		}
	}
};

void UFPArmsComponent::OnShot(AActor* Weapon, int32 Count)
{
	ShotsSeen += Count;
	CancelInspect();
	if (ActionTime >= 0.0f && Settings->bActionInterruptible && !bActionLeftOnly)
	{
		bActionStopping = true;   // a shot cuts an action clip short (not a left-arm-only one: the gun hand is free to fire)
	}
	const FFPArmsGunOverride* Ov = Settings->FindOverride(Weapon->GetClass());
	const bool bOwn = bOwnAnimActive && Ov && Ov->FPHold;
	const bool bHasMontage = bOwn ? Ov->FPFireMontage != nullptr : Obj(Weapon, TEXT("WS_FireMontage")) != nullptr;
	if (bOwn && ActiveFireMode != EFPArmsFireMode::Procedural)
	{
		FireClip = (ADSAlpha > 0.5f && Ov->FPFireAimed) ? Ov->FPFireAimed.Get() : Ov->FPFireMontage.Get();
		FireClipTime = FireClip ? 0.0f : -1.0f;
		FireStartFrame = GFrameCounter;
	}
	float ModeScale = 1.0f;
	switch (ActiveFireMode)
	{
	case EFPArmsFireMode::Auto: ModeScale = bHasMontage ? Settings->AutoWithMontageRecoilScale : 1.0f; break;
	case EFPArmsFireMode::Custom: ModeScale = Settings->CustomRecoilScale; break;
	case EFPArmsFireMode::Procedural: ModeScale = 1.0f; break;
	}
	const float Scale = ModeScale * Settings->RecoilScale * (Ov ? Ov->RecoilScale : 1.0f) * FMath::Lerp(1.0f, Settings->ADSRecoilScale, ADSAlpha);

	// Per-gun visual kick (WS_Visual*, shared with the Weapon Control Panel) or the settings' fallback.
	const float Back = float(Num(Weapon, TEXT("WS_VisualKick"), Settings->FallbackKickBack));
	const float Pitch = float(Num(Weapon, TEXT("WS_VisualPitch"), Settings->FallbackKickPitch));
	const float Roll = float(Num(Weapon, TEXT("WS_VisualRoll"), Settings->FallbackKickRoll));
	const float Up = float(Num(Weapon, TEXT("WS_VisualUp"), Settings->FallbackKickUp));
	const float Peak = FMath::Max(0.01f, float(Num(Weapon, TEXT("WS_VisualPeakTime"), Settings->FallbackPeakTime)));
	KickOmega = 1.0f / Peak;
	const float K = KickOmega * UE_EULERS_NUMBER * Scale;   // impulse velocity so the single-shot peak is close to the amplitude
	auto Add = [&](FFPSpring& S, float Amp)
	{
		if (FMath::Abs(S.X) < FMath::Abs(Amp * Scale) * Settings->MaxStack)
		{
			S.V += Amp * K;
		}
	};
	for (int32 i = 0; i < FMath::Clamp(Count, 1, 3); ++i)
	{
		Add(KickBack, Back);
		Add(KickPitch, Pitch);
		Add(KickRoll, Roll * (FMath::RandBool() ? 1.0f : -1.0f));
		Add(KickUp, Up);
		Add(KickYaw, FMath::FRandRange(-Settings->KickYawRandom, Settings->KickYawRandom));
	}
}

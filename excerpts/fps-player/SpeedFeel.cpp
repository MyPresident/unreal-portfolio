// First-person player: field of view, head bob, roll, landing dip and wind driven by real movement speed.
// Excerpt: it shows the logic and does not build on its own.

void UFPArmsComponent::UpdateSpeedFeel(float Dt, ACharacter* Character, APlayerController* PC, const FVector& Vel, const FVector& LocalVel, float Speed2D, bool bFalling)
{
	// always running: one switch for the player's speed logic (its AlwaysRun variable) and the arms (no sprint pose)
	if (!bAlwaysRunApplied)
	{
		bAlwaysRunApplied = true;
		if (!Settings->AlwaysRunVariable.IsNone() && !SetBool(Character, Settings->AlwaysRunVariable, Settings->bAlwaysRunning))
		{
			UE_LOG(LogFPArms, Warning, TEXT("Always running: the player has no bool variable %s"), *Settings->AlwaysRunVariable.ToString());
		}
		// the level's vignette, so the speed vignette adds to it instead of replacing it
		float Best = -1e9f;
		for (TActorIterator<APostProcessVolume> It(GetWorld()); It; ++It)
		{
			if (It->bUnbound && It->bEnabled && It->Settings.bOverride_VignetteIntensity && It->Priority > Best)
			{
				Best = It->Priority;
				SFSceneVignette = It->Settings.VignetteIntensity;
			}
		}
	}
	// A/B toggle key (console priority, so it also wins over a typed fp.SpeedFeel)
	if (Settings->SpeedFeelToggleKey.IsValid() && PC->WasInputKeyJustPressed(Settings->SpeedFeelToggleKey))
	{
		const bool bNow = !IsSpeedFeelOn();
		CVarFPArmsSpeedFeel->Set(bNow ? 1 : 0, ECVF_SetByConsole);
		if (GEngine)
		{
			GEngine->AddOnScreenDebugMessage(9102, 2.0f, bNow ? FColor::Green : FColor::Orange, bNow ? TEXT("Speed feel ON") : TEXT("Speed feel OFF"));
		}
	}
	const float W = FMath::FInterpTo(SpeedFeelWeight, IsSpeedFeelOn() ? 1.0f : 0.0f, Dt, 6.0f);
	SpeedFeelWeight = W < 0.002f ? 0.0f : W;
	const float Run = FMath::Max(float(Num(Character, Settings->RunSpeedVariable, Settings->FullSpeed)), 100.0f);
	const UCharacterMovementComponent* Move = Character->GetCharacterMovement();

	// speed FOV
	const float SpeedK = FMath::SmoothStep(0.0f, 1.0f, FMath::Clamp((Speed2D - Settings->SpeedFOVStart) / FMath::Max(Run - Settings->SpeedFOVStart, 1.0f), 0.0f, 1.0f));
	SFFov = FMath::FInterpTo(SFFov, SpeedK, Dt, Settings->SpeedFOVInterp);
	// dash punch: the player's dash zeroes gravity for its burst; moving faster than the run speed counts too
	const bool bDash = Move && Move->GravityScale < 0.01f;
	const float Over = FMath::Clamp((Speed2D - Run * 1.05f) / (Run * 0.6f), 0.0f, 1.0f);
	const float DashTarget = FMath::Max(bDash ? 1.0f : 0.0f, Over);
	SFDash = FMath::FInterpTo(SFDash, DashTarget, Dt, DashTarget > SFDash ? Settings->DashFOVIn : Settings->DashFOVOut);
	// strafe roll
	SFRoll = FMath::FInterpTo(SFRoll, FMath::Clamp(float(LocalVel.Y) / Run, -1.0f, 1.0f), Dt, 8.0f);
	// run bob: pi of stride phase per step; the camera is lowest at each foot strike and sways once per stride
	const float RunK = bFalling ? 0.0f : FMath::Clamp(Speed2D / Run, 0.0f, 1.2f);
	SFRun = FMath::FInterpTo(SFRun, RunK, Dt, 6.0f);
	SFStride = FMath::Fmod(SFStride + Dt * PI * Settings->RunStepsPerSecond * FMath::Sqrt(RunK), 2.0f * PI);
	// forward lean, faded out around shots
	if (ShotsSeen != SFLastShots)
	{
		SFLastShots = ShotsSeen;
		SFSinceShot = 0.0f;
	}
	SFSinceShot += Dt;
	const float FireFade = FMath::Clamp((SFSinceShot - 0.15f) / 0.5f, 0.0f, 1.0f);
	SFTilt = FMath::FInterpTo(SFTilt, SFRun * FireFade, Dt, 5.0f);
	// landing dip (impulse springs: the peak is impact x setting)
	if (!bFalling && bSFWasFalling)
	{
		const float Impact = FMath::Min(SFFallSpeed / 1000.0f, Settings->LandDipMaxScale);
		SFLandZ.V -= Impact * Settings->LandDipCm * Settings->LandDipStiffness * UE_EULERS_NUMBER;
		SFLandPitch.V -= Impact * Settings->LandDipDeg * Settings->LandDipStiffness * UE_EULERS_NUMBER;
	}
	bSFWasFalling = bFalling;
	if (bFalling)
	{
		SFFallSpeed = FMath::Max(0.0f, float(-Vel.Z));
	}
	SFLandZ.StepImpulse(Settings->LandDipStiffness, Dt);
	SFLandPitch.StepImpulse(Settings->LandDipStiffness, Dt);

	// outputs: all zero while aiming (the sight picture stays where ADS put it)
	const float Wa = W * (1.0f - ADSAlpha);
	const float Step = FMath::Sin(SFStride);
	SpeedFeelFOV = Wa * (SFFov * Settings->SpeedFOV + SFDash * Settings->DashFOV);
	SpeedFeelOffset = Wa * FVector(0.0f, Step * Settings->RunBobSide * SFRun, -(1.0f - FMath::Abs(Step)) * Settings->RunBobUp * SFRun + SFLandZ.X);
	SpeedFeelRot = FRotator(Wa * (-SFTilt * Settings->RunTilt + SFLandPitch.X), 0.0f, Wa * (SFRoll * Settings->SpeedFeelStrafeRoll + Step * Settings->RunBobRoll * SFRun));
	SpeedFeelPeak = Wa * FMath::Max(SFDash, SFFov * Settings->SpeedVignetteAtRun);

	// the player's own head-bob / landing shakes are replaced while the layer is on
	if (W > 0.5f && PC->PlayerCameraManager)
	{
		for (const TSubclassOf<UCameraShakeBase>& Shake : Settings->SpeedFeelReplacesShakes)
		{
			if (Shake)
			{
				PC->PlayerCameraManager->StopAllInstancesOfCameraShake(Shake, true);
			}
		}
	}

	// wind: silent below WindStartSpeed, full at 1.5 x the run speed (falling counts)
	if (Settings->WindSound)
	{
		const float Fast = FMath::Max(Speed2D, FMath::Abs(float(Vel.Z)) * 0.8f);
		const float WindK = FMath::Clamp((Fast - Settings->WindStartSpeed) / FMath::Max(Run * 1.5f - Settings->WindStartSpeed, 1.0f), 0.0f, 1.0f);
		const float Vol = W * Settings->WindVolume * WindK * WindK;
		if (!WindComp && Vol > 0.001f)
		{
			WindComp = UGameplayStatics::SpawnSound2D(this, Settings->WindSound, Vol, 1.0f, 0.0f, nullptr, false, false);
		}
		if (WindComp)
		{
			if (!WindComp->IsPlaying() && Vol > 0.001f)
			{
				WindComp->Play();
			}
			WindComp->SetVolumeMultiplier(FMath::Max(Vol, 0.0001f));
			WindComp->SetPitchMultiplier(FMath::Lerp(Settings->WindPitch.X, Settings->WindPitch.Y, WindK));
		}
	}

	if (CVarFPArmsDebug.GetValueOnGameThread() > 0 && GEngine)
	{
		const FString Wind = WindComp ? FString::Printf(TEXT("%.2f"), WindComp->VolumeMultiplier) : FString(TEXT("-"));
		GEngine->AddOnScreenDebugMessage(9103, 0.0f, FColor::Green, FString::Printf(
			TEXT("speed feel %s w %.2f  run %.0f speed %.0f  fov +%.1f  dash %.2f  roll %.2f pitch %.2f  bob (%.2f %.2f) cm  peak %.2f  wind %s"),
			IsSpeedFeelOn() ? TEXT("ON") : TEXT("OFF"), W, Run, Speed2D, SpeedFeelFOV, SFDash, SpeedFeelRot.Roll, SpeedFeelRot.Pitch,
			SpeedFeelOffset.Y, SpeedFeelOffset.Z, SpeedFeelPeak, *Wind));
	}
}

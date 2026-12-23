// Humanoid enemy AI: where should this enemy stand?
// Scores about 50 points around the target and takes the best reachable one nobody else has claimed.
// Excerpt: it shows the logic and does not build on its own.

FHCTacticalResult FindPosition(UWorld* World, const FHCTacticalQuery& Q, bool bKeepCandidates)
{
	FHCTacticalResult Result;
	const UHCBehaviorProfile* B = Q.Behavior;
	UNavigationSystemV1* Nav = FNavigationSystem::GetCurrent<UNavigationSystemV1>(World);
	if (!World || !B || !Nav)
	{
		return Result;
	}
	const APawn* SelfPawn = Q.Controller ? Q.Controller->GetPawn() : nullptr;
	const AActor* TargetActor = Q.Controller ? Q.Controller->GetTargetInfo().Actor.Get() : nullptr;
	const UHCPressureSubsystem* Pressure = UHCPressureSubsystem::Get(World);

	// Range band per goal.
	float Ideal = B->IdealRange;
	float Min = B->PreferredRangeMin;
	float Max = B->PreferredRangeMax;
	switch (Q.Goal)
	{
	case EHCMoveGoal::Approach: Ideal = B->bZoner ? B->IdealRange : FMath::Lerp(B->PreferredRangeMin, B->IdealRange, 0.35f); break;
	case EHCMoveGoal::Disengage: Ideal = B->PreferredRangeMax; Min = B->IdealRange; break;
	case EHCMoveGoal::CutOff: Ideal = FMath::Lerp(B->PreferredRangeMin, B->IdealRange, 0.6f); break;
	case EHCMoveGoal::Herd: Ideal = Q.HerdRange; Min = Q.HerdRange * 0.75f; Max = Q.HerdRange * 1.3f; break;
	default: break;
	}
	const float SelfToTarget = FVector::Dist2D(Q.Self, Q.Target);
	const bool bClosingGoal = Q.Goal == EHCMoveGoal::Approach
		|| (Q.Goal != EHCMoveGoal::Disengage && Q.Goal != EHCMoveGoal::BreakLineOfSight && Q.Goal != EHCMoveGoal::Search
			&& Q.Goal != EHCMoveGoal::Hold && Q.Goal != EHCMoveGoal::Herd);
	// Only where the old logic actually fails: even the nearest target-ring point (Ideal * 1.28 from the target) is
	// past the MaxMoveDistance * 1.6 cull below. Closer than that the rings score normally and nothing changes.
	const bool bFarTarget = bClosingGoal && SelfToTarget > Max * 1.15f && SelfToTarget - Ideal * 1.28f > B->MaxMoveDistance * 1.6f;
	// Herding holds a tight distance: close enough that walking past it is a real risk.
	const float Sigma = Q.Goal == EHCMoveGoal::Herd ? FMath::Max(Q.HerdRange * 0.35f, 120.0f) : FMath::Max((Max - Min) * 0.5f, 220.0f);
	const bool bHerdGoal = Q.Goal == EHCMoveGoal::Herd;
	const float WHerd = bHerdGoal ? B->WeightHerd : 0.0f;

	// Weights per goal (Auto = profile weights).
	float WRange = B->WeightRange, WLos = B->WeightLineOfSight, WFlank = B->WeightFlank, WCut = B->WeightCutOff * (0.5f + Q.Aggression);
	float WSep = B->WeightSeparation, WCover = B->WeightCover, WHeight = B->WeightHeight;
	bool bWantLOS = true;
	switch (Q.Goal)
	{
	case EHCMoveGoal::KeepRange: WRange *= 2.0f; break;
	case EHCMoveGoal::FiringAngle: WLos *= 1.6f; WFlank *= 1.3f; break;
	case EHCMoveGoal::Flank: WFlank *= 2.2f; break;
	case EHCMoveGoal::CutOff: WCut *= 2.5f; break;
	case EHCMoveGoal::BreakLineOfSight: bWantLOS = false; WRange *= 0.5f; WFlank = 0.0f; WCut = 0.0f; WCover *= 2.0f; break;
	case EHCMoveGoal::Disengage: WRange *= 1.8f; WCut = 0.0f; break;
	case EHCMoveGoal::Approach: WRange *= 1.6f; break;
	case EHCMoveGoal::Herd: WRange *= 1.5f; WFlank = 0.0f; WCover = 0.0f; WHeight = 0.0f; WCut *= 0.6f; break;
	default: break;
	}
	if (bFarTarget)
	{
		// Out of range: getting there is the job. Keeping line of sight / flanking from 25 m must not outvote progress.
		WLos *= 0.35f; WFlank *= 0.3f; WCut *= 0.3f;
	}

	TArray<FVector> Allies;
	if (Pressure)
	{
		Pressure->GetAllyLocations(SelfPawn, Allies);
	}
	TArray<float> AllyAngles;
	for (const FVector& A : Allies)
	{
		const FVector D = (A - Q.Target).GetSafeNormal2D();
		AllyAngles.Add(FMath::RadiansToDegrees(FMath::Atan2(D.Y, D.X)));
	}

	// Melee groups: each enemy works toward its own spot around the target and avoids paths through allies.
	const bool bSlots = B->bUseMeleeSlots && Pressure && TargetActor && SelfPawn;
	const float SlotAngle = bSlots ? Pressure->GetMeleeSlotAngle(SelfPawn, TargetActor, B->MeleeSlotCount) : 0.0f;
	const float SlotWidth = 360.0f / FMath::Max(B->MeleeSlotCount, 2);

	// Candidate points: rings around the target plus a local ring around self.
	TArray<FVector, TInlineAllocator<64>> Raw;
	const float Phase = FMath::FRandRange(0.0f, 25.0f);
	const float Radii[3] = { Ideal * 0.78f, Ideal, Ideal * 1.28f };
	for (float R : Radii)
	{
		for (int32 i = 0; i < 14; ++i)
		{
			const float A = FMath::DegreesToRadians(Phase + i * (360.0f / 14.0f));
			Raw.Add(Q.Target + FVector(FMath::Cos(A), FMath::Sin(A), 0.0f) * R);
		}
	}
	for (int32 i = 0; i < 8; ++i)
	{
		const float A = FMath::DegreesToRadians(Phase + i * 45.0f);
		Raw.Add(Q.Self + FVector(FMath::Cos(A), FMath::Sin(A), 0.0f) * (Q.bStuck ? 650.0f : 480.0f));
	}
	// Far targets: points along the real nav path toward the target (they also go around corners and through doors).
	const int32 FirstPathPoint = Raw.Num();
	TArray<float, TInlineAllocator<4>> PathProgress; // path distance gained, per path point (same order as in Raw)
	if (bFarTarget)
	{
		if (UNavigationPath* ToTarget = Nav->FindPathToLocationSynchronously(World, Q.Self, Q.Target, const_cast<APawn*>(SelfPawn)))
		{
			const TArray<FVector>& Pts = ToTarget->PathPoints;
			if (ToTarget->IsValid() && Pts.Num() >= 2)
			{
				const float Usable = FMath::Max(ToTarget->GetPathLength() - Ideal, 0.0f);
				for (const float Frac : { 0.5f, 0.8f, 1.0f })
				{
					const float Want = FMath::Min(B->MaxMoveDistance * Frac, Usable);
					if (Want < FMath::Max(B->MinMoveDistance, 150.0f))
					{
						continue;
					}
					float Acc = 0.0f;
					for (int32 i = 1; i < Pts.Num(); ++i)
					{
						const float Seg = FVector::Dist(Pts[i - 1], Pts[i]);
						if (Acc + Seg >= Want)
						{
							Raw.Add(FMath::Lerp(Pts[i - 1], Pts[i], (Want - Acc) / FMath::Max(Seg, 1.0f)));
							PathProgress.Add(Want);
							break;
						}
						Acc += Seg;
					}
				}
			}
		}
	}

	const FVector TargetFwd = Q.TargetForward.GetSafeNormal2D();
	const float TargetSpeed = Q.TargetVelocity.Size2D();
	const FVector Predicted = Q.Target + Q.TargetVelocity * 1.1f;
	const FVector ToTargetFromSelf = (Q.Target - Q.Self).GetSafeNormal2D();

	struct FScored { FVector Loc; float Score; EHCPositionReason Reason; bool bLos; bool bPath; bool bClaimed; };
	TArray<FScored, TInlineAllocator<64>> Scored;
	const bool bExclusive = CVarClaimsExclusive.GetValueOnGameThread() != 0 && Pressure && SelfPawn;
	const float ClaimRadius = CVarClaimsRadius.GetValueOnGameThread() > 0.0f ? CVarClaimsRadius.GetValueOnGameThread()
		: FMath::Clamp(B->CrowdSeparation * GetDefault<UHCSettings>()->ClaimRadiusScale, 150.0f, 260.0f);

	for (int32 RawIndex = 0; RawIndex < Raw.Num(); ++RawIndex)
	{
		const FVector& P = Raw[RawIndex];
		FNavLocation Projected;
		if (!Nav->ProjectPointToNavigation(P, Projected, FVector(220.0f, 220.0f, 450.0f)))
		{
			continue;
		}
		const FVector C = Projected.Location;
		const float Move = FVector::Dist2D(C, Q.Self);
		if (Move > B->MaxMoveDistance * 1.6f)
		{
			continue;
		}
		const float D = FVector::Dist2D(C, Q.Target);
		const bool bLos = HasLineOfSight(World, C, Q.Target, SelfPawn, TargetActor);

		const float RangeTerm = FMath::Exp(-FMath::Square((D - Ideal) / Sigma));
		// Far targets: the range term is flat out here, so reward real progress toward the target (path distance for
		// the points on the nav path, straight-line distance for the rest), faded out where the range term takes over.
		float ProgressTerm = 0.0f;
		if (bFarTarget)
		{
			const int32 PathIdx = RawIndex - FirstPathPoint;
			const float Gain = PathProgress.IsValidIndex(PathIdx) ? PathProgress[PathIdx] : (SelfToTarget - D);
			ProgressTerm = FMath::Clamp(Gain / FMath::Max(B->MaxMoveDistance, 100.0f), -1.0f, 1.0f) * (1.0f - RangeTerm);
		}
		const float LosTerm = (bLos == bWantLOS) ? 1.0f : -1.0f;

		const FVector DirTC = (C - Q.Target).GetSafeNormal2D();
		const float CosFacing = FVector::DotProduct(TargetFwd, DirTC);
		const float FlankTerm = FMath::Clamp((1.0f - CosFacing) / 1.6f, 0.0f, 1.0f);

		float SpreadTerm = 1.0f;
		if (AllyAngles.Num() > 0)
		{
			const float CandAngle = FMath::RadiansToDegrees(FMath::Atan2(DirTC.Y, DirTC.X));
			float MinDiff = 180.0f;
			for (float AA : AllyAngles)
			{
				MinDiff = FMath::Min(MinDiff, WrapAngle(CandAngle - AA));
			}
			SpreadTerm = FMath::Clamp(MinDiff / 70.0f, 0.0f, 1.0f);
		}

		float CutTerm = 0.0f;
		if (TargetSpeed > 250.0f)
		{
			CutTerm = FMath::Clamp((D - FVector::Dist2D(C, Predicted)) / (TargetSpeed * 1.1f), -1.0f, 1.0f);
		}

		float CoverTerm = 0.0f;
		if (bLos && WCover > 0.0f)
		{
			FHitResult Low;
			FCollisionQueryParams LQ(SCENE_QUERY_STAT(HCTacticsCover), false, SelfPawn);
			if (TargetActor) { LQ.AddIgnoredActor(TargetActor); }
			if (World->LineTraceSingleByChannel(Low, C + FVector(0, 0, 55), Q.Target, ECC_Visibility, LQ) && Low.Distance < 260.0f)
			{
				CoverTerm = 1.0f;
			}
		}
		const float HeightTerm = FMath::Clamp((C.Z + 90.0f - Q.Target.Z) / 250.0f, -1.0f, 1.0f);
		const float Crowd = Pressure ? Pressure->GetCrowdPenalty(SelfPawn, C, B->CrowdSeparation) : 0.0f;
		float StuckPenalty = 0.0f;
		for (const FVector& Spot : Q.AvoidSpots)
		{
			const float SpotDist = FVector::Dist2D(Spot, C);
			StuckPenalty += SpotDist < 250.0f ? 1.5f * (1.0f - SpotDist / 250.0f) : 0.0f;
		}

		// A herder on its spot should stay put, not wander to show movement.
		float MoveTerm = bHerdGoal ? 0.0f : 0.2f * (1.0f - FMath::Min(FMath::Abs(Move - 650.0f) / 650.0f, 1.0f));
		if (Move < B->MinMoveDistance && Q.Goal != EHCMoveGoal::Hold && !bHerdGoal)
		{
			MoveTerm -= 0.6f;
		}
		if (Move > B->MaxMoveDistance)
		{
			MoveTerm -= 0.8f * (Move - B->MaxMoveDistance) / B->MaxMoveDistance;
		}
		// Do not walk through the target to get to the other side.
		const FVector ToCand = (C - Q.Self).GetSafeNormal2D();
		if (FVector::DotProduct(ToCand, ToTargetFromSelf) > 0.6f && D < FVector::Dist2D(Q.Self, Q.Target) && Q.Goal != EHCMoveGoal::Approach && Q.Goal != EHCMoveGoal::CutOff)
		{
			MoveTerm -= 0.35f;
		}
		float Lateral = 0.0f;
		if (Q.bTargetAimingAtMe)
		{
			Lateral = FMath::Abs(FVector::CrossProduct(ToTargetFromSelf, ToCand).Z) * 0.35f;
		}
		float Hysteresis = 0.0f;
		if (Q.bHasCurrentDestination && FVector::Dist2D(C, Q.CurrentDestination) < 200.0f)
		{
			Hysteresis = 0.3f;
		}
		float SlotTerm = 0.0f;
		if (bSlots)
		{
			const float CandBearing = FMath::RadiansToDegrees(FMath::Atan2(DirTC.Y, DirTC.X));
			SlotTerm = 1.0f - FMath::Clamp(WrapAngle(CandBearing - SlotAngle) / SlotWidth, 0.0f, 1.0f);
			// A path straight through an ally gets blocked (doorways): prefer going around.
			for (const FVector& A : Allies)
			{
				if (FVector::Dist2D(FMath::ClosestPointOnSegment(A, Q.Self, C), A) < 90.0f && FVector::Dist2D(Q.Self, A) < Move)
				{
					SlotTerm -= 0.5f;
					break;
				}
			}
		}
		// Herd: stand where the target's open space is, so backing away from us means backing into the walls.
		const float HerdTerm = (bHerdGoal && !Q.EscapeDir.IsNearlyZero()) ? FVector::DotProduct(DirTC, Q.EscapeDir) : 0.0f;
		FVector NavHit;
		const bool bDetour = UNavigationSystemV1::NavigationRaycast(World, Q.Self, C, NavHit);

		// Weighted contributions, used both for the score and for the reason.
		const float cRange = WRange * RangeTerm;
		const float cProgress = WRange * ProgressTerm;
		const float cLos = WLos * LosTerm;
		const float cFlank = WFlank * FlankTerm;
		const float cSpread = WFlank * 0.6f * SpreadTerm;
		const float cCut = WCut * CutTerm;
		const float cCover = WCover * CoverTerm;
		const float cHerd = WHerd * HerdTerm;
		const float Score = cRange + cProgress + cLos + cFlank + cSpread + cCut + cCover + cHerd + WHeight * HeightTerm - WSep * Crowd
			+ B->WeightMeleeSlot * SlotTerm * (bFarTarget ? 0.3f : 1.0f)
			+ MoveTerm + Lateral + Hysteresis - (bDetour ? 0.15f : 0.0f) - StuckPenalty + FMath::FRandRange(0.0f, 0.06f);

		EHCPositionReason Reason = EHCPositionReason::KeepRange;
		float Best = cRange;
		auto Consider = [&](float V, EHCPositionReason R) { if (V > Best) { Best = V; Reason = R; } };
		Consider(bWantLOS ? cLos * 0.8f : 0.0f, EHCPositionReason::FiringAngle);
		Consider(cFlank, EHCPositionReason::Flank);
		Consider(cSpread, EHCPositionReason::Spread);
		Consider(cCut, EHCPositionReason::CutOffEscape);
		Consider(cCover, EHCPositionReason::FiringAngle);
		switch (Q.Goal)
		{
		case EHCMoveGoal::Approach: Reason = EHCPositionReason::Approach; break;
		case EHCMoveGoal::Disengage: Reason = EHCPositionReason::Disengage; break;
		case EHCMoveGoal::BreakLineOfSight: Reason = EHCPositionReason::BreakLineOfSight; break;
		case EHCMoveGoal::Herd: Reason = Q.bStuck ? EHCPositionReason::Unstuck : (Q.bHoldExit ? EHCPositionReason::HoldExit : EHCPositionReason::Herd); break;
		default:
			if (Q.bStuck) { Reason = EHCPositionReason::Unstuck; }
			else if (bLos && Q.PredictableTime > 1.0f && Reason != EHCPositionReason::CutOffEscape) { Reason = EHCPositionReason::Opening; }
			break;
		}
		const bool bOnPath = PathProgress.IsValidIndex(RawIndex - FirstPathPoint);
		const bool bClaimed = bExclusive && !bOnPath && Pressure->IsSpotClaimed(SelfPawn, C, ClaimRadius);
		Scored.Add({ C, Score, Reason, bLos, bOnPath, bClaimed });
	}

	Scored.Sort([](const FScored& A, const FScored& B2) { return A.Score > B2.Score; });

	// Reachability check on the best few (real path, not too long). Pass 0 = unclaimed spots only; pass 1 (only when
	// pass 0 found nothing) = the old pick, so exclusivity alone never drops the enemy into the sidestep fallback.
	if (bExclusive)
	{
		++GClaimPlans;
	}
	for (int32 Pass = bExclusive ? 0 : 1; Pass < 2 && !Result.bFound; ++Pass)
	{
		if (Pass == 1 && bExclusive)
		{
			++GClaimFallback;
		}
		int32 Checked = 0;
		for (const FScored& S : Scored)
		{
			if (Pass == 0 && S.bClaimed)
			{
				++GClaimSkipped;
				continue;
			}
			if (Checked++ >= 4)
			{
				break;
			}
			UNavigationPath* Path = Nav->FindPathToLocationSynchronously(World, Q.Self, S.Loc, const_cast<APawn*>(SelfPawn));
			if (!Path || !Path->IsValid() || Path->IsPartial())
			{
				continue;
			}
			const float Straight = FVector::Dist(Q.Self, S.Loc);
			// Points taken ALONG the nav path to a far target are allowed to go around corners (U-turns, doorways).
			if (!S.bPath && Path->GetPathLength() > Straight * 2.4f + 300.0f)
			{
				continue;
			}
			Result.bFound = true;
			Result.Location = S.Loc;
			Result.Reason = S.Reason;
			Result.Score = S.Score;
			break;
		}
	}

	if (bKeepCandidates)
	{
		for (const FScored& S : Scored)
		{
			FHCTacticalCandidate& C = Result.Candidates.AddDefaulted_GetRef();
			C.Location = S.Loc;
			C.Score = S.Score;
			C.Reason = S.Reason;
			C.bLineOfSight = S.bLos;
		}
	}
	return Result;
}
